"""Cron-triggered patrol dispatcher.

Scans all harness-labelled issues, acquires a lock for each, and dispatches
the appropriate action (plan / implement / validate) based on the current
harness label.
"""
from __future__ import annotations

import uuid
from pathlib import Path

import yaml

from cli.github_client import (
    get_harness_label,
    list_harness_issues,
    post_comment,
    transition_label,
)
from engine.coder_agent import invoke_coder
from engine.dispatcher import get_next_action, release_lock, try_acquire_lock
from engine.models import Plan, Progress, SubtaskProgress
from engine.notifier import (
    blocked,
    plan_ready,
    send,
    validation_failed,
    validation_passed,
)
from engine.planner_agent import invoke_planner
from engine.router import build_execution_order, route_subtask
from engine.validator import format_report_markdown, run_validation


def run_patrol(*, config_path: Path) -> None:
    """Load config and dispatch every harness issue found in the repo."""
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    repo = config["repo"]
    issues_dir = config_path.parent / "issues"
    issues_dir.mkdir(parents=True, exist_ok=True)

    issues = list_harness_issues(repo)
    run_id = uuid.uuid4().hex

    for issue in issues:
        issue_number = issue["number"]
        issue_dir = issues_dir / str(issue_number)
        issue_dir.mkdir(parents=True, exist_ok=True)

        if not try_acquire_lock(issue_dir, run_id=run_id):
            continue
        try:
            dispatch_issue(issue=issue, config=config, issues_dir=issues_dir)
        finally:
            release_lock(issue_dir)


def dispatch_issue(*, issue: dict, config: dict, issues_dir: Path) -> None:
    """Route a single issue to the correct handler based on its harness label."""
    label = get_harness_label(issue)
    if label is None:
        return

    action = get_next_action(label)
    if action is None or action == "wait":
        return

    issue_number = issue["number"]
    issue_dir = issues_dir / str(issue_number)
    issue_dir.mkdir(parents=True, exist_ok=True)

    if action == "plan":
        _handle_plan(issue=issue, config=config, issue_dir=issue_dir)
    elif action == "implement":
        _handle_implement(issue=issue, config=config, issue_dir=issue_dir)
    elif action == "validate":
        _handle_validate(issue=issue, config=config, issue_dir=issue_dir)


# ---------------------------------------------------------------------------
# Internal handlers
# ---------------------------------------------------------------------------


def _handle_plan(*, issue: dict, config: dict, issue_dir: Path) -> None:
    """Invoke the planner agent and post results."""
    repo = config["repo"]
    issue_number = issue["number"]
    label = get_harness_label(issue) or "harness:new"

    transition_label(repo, issue_number, label, "harness:planning")

    result = invoke_planner(
        repo=repo,
        issue_number=issue_number,
        issue_title=issue.get("title", ""),
        issue_body=issue.get("body", ""),
        work_dir=issue_dir,
    )

    if not result.success:
        note = blocked(issue_number, repo, reason=result.error)
        send(note)
        transition_label(repo, issue_number, "harness:planning", "harness:blocked")
        return

    plan = result.plan
    summary = f"## Plan for #{issue_number}\n\n"
    if plan is not None:
        summary += f"**{len(plan.subtasks)}** subtask(s):\n"
        for st in plan.subtasks:
            summary += f"- `{st.id}` {st.title} ({st.executor})\n"
    post_comment(repo, issue_number, summary)

    subtask_count = len(plan.subtasks) if plan else 0
    issue_url = f"https://github.com/{repo}/issues/{issue_number}"
    note = plan_ready(issue_number, repo, subtask_count, issue_url)
    send(note)

    transition_label(repo, issue_number, "harness:planning", "harness:plan-review")


def _handle_implement(*, issue: dict, config: dict, issue_dir: Path) -> None:
    """Walk through subtasks and invoke the coder agent for each."""
    repo = config["repo"]
    issue_number = issue["number"]

    plan_path = issue_dir / "plan.json"
    if not plan_path.exists():
        note = blocked(issue_number, repo, reason="plan.json not found")
        send(note)
        label = get_harness_label(issue) or "harness:implementing"
        transition_label(repo, issue_number, label, "harness:blocked")
        return

    plan = Plan.model_validate_json(plan_path.read_text(encoding="utf-8"))
    ordered = build_execution_order(plan.subtasks)

    progress_path = issue_dir / "progress.json"
    if progress_path.exists():
        progress = Progress.model_validate_json(progress_path.read_text(encoding="utf-8"))
    else:
        progress = Progress(
            issue=issue_number,
            phase="implementing",
            subtasks=[SubtaskProgress(id=st.id) for st in ordered],
        )

    done_ids = {sp.id for sp in progress.subtasks if sp.status == "done"}
    branch = f"harness/{issue_number}"

    for subtask in ordered:
        if subtask.id in done_ids:
            continue

        executor = route_subtask(subtask)
        coder_result = invoke_coder(
            subtask_id=subtask.id,
            subtask_title=subtask.title,
            subtask_description=subtask.reason,
            acceptance=subtask.acceptance,
            executor=executor,
            work_dir=issue_dir,
            branch=branch,
        )

        # Update progress
        for sp in progress.subtasks:
            if sp.id == subtask.id:
                sp.status = "done" if coder_result.success else "error"
                if not coder_result.success:
                    sp.error = coder_result.error
                break

        # Checkpoint
        progress_path.write_text(progress.model_dump_json(indent=2), encoding="utf-8")

        if not coder_result.success:
            note = blocked(issue_number, repo, reason=f"Subtask {subtask.id} failed: {coder_result.error}")
            send(note)
            current_label = get_harness_label(issue) or "harness:implementing"
            transition_label(repo, issue_number, current_label, "harness:blocked")
            return

    transition_label(
        repo, issue_number,
        get_harness_label(issue) or "harness:implementing",
        "harness:validating",
    )


def _handle_validate(*, issue: dict, config: dict, issue_dir: Path) -> None:
    """Run validation rules and post the report."""
    repo = config["repo"]
    issue_number = issue["number"]

    progress_path = issue_dir / "progress.json"
    if progress_path.exists():
        progress = Progress.model_validate_json(progress_path.read_text(encoding="utf-8"))
    else:
        progress = Progress(issue=issue_number, phase="validating")

    rules_dirs = [Path("rules")]
    report = run_validation(rules_dirs=rules_dirs)

    markdown = format_report_markdown(report)
    post_comment(repo, issue_number, markdown)

    current_label = get_harness_label(issue) or "harness:validating"

    if report.overall_passed:
        pr_url = f"https://github.com/{repo}/issues/{issue_number}"
        note = validation_passed(issue_number, repo, report.pass_count, report.total_count, pr_url)
        send(note)
        transition_label(repo, issue_number, current_label, "harness:human-review")
    elif progress.attempt < progress.max_attempts:
        progress = progress.model_copy(update={"attempt": progress.attempt + 1})
        progress_path.write_text(progress.model_dump_json(indent=2), encoding="utf-8")
        issues_list = [r.message for r in report.results if not r.passed]
        note = validation_failed(issue_number, repo, issues_list)
        send(note)
        transition_label(repo, issue_number, current_label, "harness:implementing")
    else:
        note = blocked(issue_number, repo, reason="Max validation attempts reached")
        send(note)
        transition_label(repo, issue_number, current_label, "harness:blocked")
