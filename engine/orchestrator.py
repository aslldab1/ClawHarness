"""Python orchestrator for ClawHarness — deterministic dispatch decisions.

Replaces the LLM-based Orchestration Skill for 95%+ of state transitions.
Reads GitHub Issues → matches YAML state rules → validates contracts →
outputs dispatch-queue.json.
"""
from __future__ import annotations

import json
import logging
import os
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from engine.contract_validator import ContractValidator
from engine.github_client import GitHubClient, HarnessMeta
from engine.human_review import parse_review_comments
from engine import state_engine

logger = logging.getLogger(__name__)

HARNESS_LABELS = (
    "harness:new",
    "harness:planning",
    "harness:plan-review",
    "harness:implementing",
    "harness:validating",
    "harness:human-review",
    "harness:done",
    "harness:blocked",
)

PLAN_REVIEW_COMMANDS = {"/approve-plan": "approve_plan"}


@dataclass
class DispatchEntry:
    """A single entry in the dispatch queue."""

    repo: str
    issue: int
    skill: str | None = None
    model: str = "sonnet"
    branch: str | None = None
    child_issue: int | None = None
    action: str = "dispatch"
    reason: str | None = None
    human_feedback: str | None = None

    def to_dict(self) -> dict:
        d = {k: v for k, v in asdict(self).items() if v is not None}
        return d


class Orchestrator:
    """Main orchestration engine — deterministic state transitions."""

    def __init__(
        self,
        repo: str,
        work_dir: str,
        harness_dir: str | None = None,
    ) -> None:
        self.repo = repo
        self.work_dir = work_dir
        self.harness_dir = harness_dir or str(
            Path(__file__).resolve().parent.parent
        )
        self.gh = GitHubClient(repo)
        self.validator = ContractValidator()

        rules_dir = Path(self.harness_dir) / "rules" / "state-transitions"
        self.rules = state_engine.load_rules(rules_dir)

    def run(self) -> list[DispatchEntry]:
        """Execute one orchestration round.

        Returns the dispatch queue (also written to dispatch-queue.json).
        """
        issues = self.gh.list_harness_issues()
        queue: list[DispatchEntry] = []
        seen: set[tuple[int, int | None, str | None]] = set()

        for issue in issues:
            entries = self._process_issue(issue)
            for entry in entries:
                key = (entry.issue, entry.child_issue, entry.skill)
                if key not in seen:
                    seen.add(key)
                    queue.append(entry)

        self._write_dispatch_queue(queue)
        return queue

    def _process_issue(self, issue: dict) -> list[DispatchEntry]:
        """Process a single issue and return dispatch entries."""
        number = issue["number"]
        labels = [l["name"] for l in issue.get("labels", [])]
        harness_label = self._get_harness_label(labels)

        if harness_label is None:
            return []

        # Skip terminal states
        if harness_label in ("harness:done", "harness:blocked"):
            return []

        # Build context for state engine
        context = self._build_context(issue, harness_label)

        # Match state rules
        result = state_engine.match(self.rules, harness_label, context)

        if result is None:
            logger.warning(
                "No rule matched for #%d state=%s, generating llm_fallback",
                number,
                harness_label,
            )
            return [
                DispatchEntry(
                    repo=self.repo,
                    issue=number,
                    action="llm_fallback",
                    reason=f"no rule matched state={harness_label}",
                )
            ]

        entries: list[DispatchEntry] = []

        # Execute label actions
        for action in result.label_actions:
            if action.value:
                try:
                    self.gh.transition_label(
                        number,
                        from_label=harness_label,
                        to_label=action.value,
                    )
                    logger.info(
                        "#%d: %s → %s (rule: %s)",
                        number,
                        harness_label,
                        action.value,
                        result.transition_name,
                    )
                except RuntimeError as e:
                    logger.error("#%d: label transition failed: %s", number, e)

        # Handle dispatch actions
        for action in result.actions:
            if action.type == "dispatch" and action.skill:
                entry = self._build_dispatch_entry(
                    issue, action.skill, action.model or "sonnet"
                )
                if entry is not None:
                    entries.append(entry)

            elif action.type == "dispatch_children":
                child_entries = self._dispatch_children(
                    issue, action.target_label
                )
                entries.extend(child_entries)

            elif action.type == "reopen_failed_children":
                self._reopen_failed_children(issue)

        return entries

    def _build_dispatch_entry(
        self, issue: dict, skill: str, model: str
    ) -> DispatchEntry | None:
        """Build a dispatch entry, running contract validation for generator.

        For child issues (has parent), sets issue=parent, child_issue=child
        so patrol.sh uses the single-branch model correctly.
        """
        number = issue["number"]
        body = issue.get("body", "") or ""

        # Detect parent for single-branch model
        parent_match = re.search(r"- parent: #(\d+)", body)
        if parent_match:
            parent_number = int(parent_match.group(1))
            branch = f"harness/issue-{parent_number}"
            issue_field = parent_number
            child_field = number
        else:
            branch = f"harness/issue-{number}"
            issue_field = number
            child_field = None

        if skill == "generator":
            # Contract validation
            title = issue.get("title", "")
            result = self.validator.validate_for_generator(title, body)
            if not result.passed:
                logger.warning(
                    "#%d: contract validation failed: %s",
                    number,
                    result.error_summary,
                )
                self._block_issue(number, result.errors)
                return None

        return DispatchEntry(
            repo=self.repo,
            issue=issue_field,
            skill=skill,
            model=model,
            branch=branch,
            child_issue=child_field,
        )

    def _dispatch_children(
        self, parent_issue: dict, target_label: str | None
    ) -> list[DispatchEntry]:
        """Dispatch generator for child issues with the target label."""
        parent_number = parent_issue["number"]
        children = self.gh.list_child_issues(parent_number)
        entries: list[DispatchEntry] = []

        for child in children:
            if child.get("state") != "OPEN":
                continue
            child_labels = [l["name"] for l in child.get("labels", [])]
            child_harness = self._get_harness_label(child_labels)

            if target_label and child_harness != target_label:
                continue

            child_number = child["number"]
            title = child.get("title", "")
            body = child.get("body", "") or ""

            # Contract validation for generator dispatch
            result = self.validator.validate_for_generator(title, body)
            if not result.passed:
                logger.warning(
                    "#%d (child of #%d): contract validation failed",
                    child_number,
                    parent_number,
                )
                self._block_issue(child_number, result.errors)
                continue

            entries.append(
                DispatchEntry(
                    repo=self.repo,
                    issue=parent_number,
                    child_issue=child_number,
                    skill="generator",
                    model="sonnet",
                    branch=f"harness/issue-{parent_number}",
                )
            )

        return entries

    def _reopen_failed_children(self, issue: dict) -> None:
        """Reopen closed child issues for retry."""
        parent_number = issue["number"]
        children = self.gh.list_child_issues(parent_number)
        for child in children:
            if child.get("state") == "CLOSED":
                child_number = child["number"]
                try:
                    self.gh.reopen_issue(child_number)
                    self.gh.add_comment(
                        child_number,
                        "🔄 Orchestration: 重新打开以进行 Generator 重试",
                    )
                    logger.info(
                        "#%d: reopened child #%d for retry",
                        parent_number,
                        child_number,
                    )
                except RuntimeError as e:
                    logger.error(
                        "#%d: failed to reopen child #%d: %s",
                        parent_number,
                        child_number,
                        e,
                    )

    def _block_issue(self, number: int, errors: tuple[str, ...]) -> None:
        """Block an issue due to contract validation failure."""
        try:
            self.gh.add_label(number, "harness:blocked")
            error_list = "\n".join(f"- {e}" for e in errors)
            self.gh.add_comment(
                number,
                f"🚫 合约校验失败，禁止派发 Generator:\n\n{error_list}\n\n"
                "请修复上述问题后将 label 切回 `harness:new`。",
            )
        except RuntimeError as e:
            logger.error("#%d: failed to block issue: %s", number, e)

    def _build_context(self, issue: dict, harness_label: str) -> dict[str, Any]:
        """Build the context dict for state engine matching."""
        number = issue["number"]
        body = issue.get("body", "") or ""

        # Parse harness:meta from comments
        meta = self.gh.get_latest_meta(number)
        meta_dict: dict[str, Any] = {}
        if meta:
            meta_dict = {
                "evaluator_result": meta.evaluator_result,
                "generator_attempts": meta.generator_attempts,
                "planner_reattempts": meta.planner_reattempts,
                "last_fail_reason": meta.last_fail_reason,
                "needs_plan_review": meta.needs_plan_review,
            }

        # Check parent/child relationships
        has_parent = bool(re.search(r"- parent: #\d+", body))
        has_required_sections = (
            "## 任务描述" in body and "## 验收标准" in body
        )

        # Children info
        children = self.gh.list_child_issues(number)
        children_count = len(children)
        all_closed = (
            children_count > 0
            and all(c.get("state") == "CLOSED" for c in children)
        )
        has_open_new = any(
            self._get_harness_label(
                [l["name"] for l in c.get("labels", [])]
            )
            == "harness:new"
            for c in children
            if c.get("state") == "OPEN"
        )
        has_open_implementing = any(
            self._get_harness_label(
                [l["name"] for l in c.get("labels", [])]
            )
            == "harness:implementing"
            for c in children
            if c.get("state") == "OPEN"
        )

        # Review commands (for plan-review and human-review states)
        review_dict: dict[str, Any] = {"command": None}
        if harness_label in ("harness:plan-review", "harness:human-review"):
            comments = self.gh.list_comments(number)
            acked_id = meta.last_acked_comment_id if meta else None
            reject_streak = meta.reject_streak if meta else 0

            if harness_label == "harness:plan-review":
                review_dict = self._parse_plan_review(comments, acked_id)
            else:
                from engine.human_review import parse_review_comments

                decision = parse_review_comments(
                    comments,
                    last_acked_id=acked_id,
                    reject_streak=reject_streak,
                )
                review_dict = {"command": decision.command}

        return {
            "issue": {
                "number": number,
                "has_parent": has_parent,
                "has_required_sections": has_required_sections,
            },
            "meta": meta_dict,
            "children": {
                "count": children_count,
                "all_closed": all_closed,
                "has_open_new": has_open_new,
                "has_open_implementing": has_open_implementing,
            },
            "review": review_dict,
        }

    @staticmethod
    def _parse_plan_review(
        comments: list[dict], last_acked_id: int | None
    ) -> dict[str, Any]:
        """Parse /approve-plan command from plan-review comments."""
        sorted_comments = sorted(
            comments, key=lambda c: int(c.get("id") or 0)
        )
        for c in sorted_comments:
            comment_id = int(c.get("id") or 0)
            if last_acked_id is not None and comment_id <= last_acked_id:
                continue
            author = c.get("author") or {}
            if author.get("is_bot"):
                continue
            body_stripped = (c.get("body") or "").strip().lower()
            if body_stripped in PLAN_REVIEW_COMMANDS:
                return {
                    "command": PLAN_REVIEW_COMMANDS[body_stripped],
                    "ack_comment_id": comment_id,
                }
        return {"command": None}

    @staticmethod
    def _get_harness_label(labels: list[str]) -> str | None:
        """Return the first harness:* label found, or None."""
        for label in labels:
            if label in HARNESS_LABELS:
                return label
        return None

    def _write_dispatch_queue(self, queue: list[DispatchEntry]) -> None:
        """Write dispatch queue to JSON file."""
        queue_path = Path(self.work_dir) / "dispatch-queue.json"
        data = [e.to_dict() for e in queue]
        queue_path.write_text(json.dumps(data, indent=2, ensure_ascii=False))
        logger.info("Wrote %d entries to %s", len(data), queue_path)


def main() -> int:
    """CLI entry point for orchestrator."""
    import sys

    repo = os.environ.get("HARNESS_REPO", "")
    work_dir = os.environ.get("HARNESS_WORK_DIR", "")
    harness_dir = os.environ.get("HARNESS_DIR", "")

    if not repo or not work_dir:
        print(
            "Usage: HARNESS_REPO=owner/repo HARNESS_WORK_DIR=/path "
            "python3 -m engine.orchestrator",
            file=sys.stderr,
        )
        return 2

    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    orch = Orchestrator(
        repo=repo,
        work_dir=work_dir,
        harness_dir=harness_dir or None,
    )
    queue = orch.run()
    print(f"Dispatched {len(queue)} entries")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
