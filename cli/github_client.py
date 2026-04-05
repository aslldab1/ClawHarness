from __future__ import annotations

import json
import subprocess
from typing import Optional

HARNESS_LABELS: list[tuple[str, str, str]] = [
    ("harness:new", "0E8A16", "New issue, awaiting planning"),
    ("harness:planning", "1D76DB", "Plan is being generated"),
    ("harness:plan-review", "FBCA04", "Plan ready, awaiting human approval"),
    ("harness:implementing", "1D76DB", "Code implementation in progress"),
    ("harness:validating", "D93F0B", "Automated validation running"),
    ("harness:human-review", "FBCA04", "Validation passed, awaiting human review"),
    ("harness:done", "0E8A16", "Completed and merged"),
    ("harness:blocked", "B60205", "Blocked, needs human intervention"),
]


def _run_gh(args: list[str], input_text: Optional[str] = None) -> str:
    """Run a ``gh`` CLI command and return its stdout."""
    result = subprocess.run(
        ["gh", *args],
        capture_output=True,
        text=True,
        input=input_text,
        check=True,
    )
    return result.stdout.strip()


def list_harness_issues(repo: str) -> list[dict]:
    """List open issues that carry any ``harness:`` label."""
    raw = _run_gh([
        "issue", "list",
        "--repo", repo,
        "--label", "harness:new,harness:planning,harness:plan-review,harness:implementing,"
        "harness:validating,harness:human-review,harness:done,harness:blocked",
        "--state", "open",
        "--json", "number,title,labels,body",
    ])
    if not raw:
        return []
    return json.loads(raw)


def get_issue(repo: str, issue_number: int) -> dict:
    """Fetch a single issue by number."""
    raw = _run_gh([
        "issue", "view",
        str(issue_number),
        "--repo", repo,
        "--json", "number,title,labels,body",
    ])
    return json.loads(raw)


def add_label(repo: str, issue_number: int, label: str) -> None:
    """Add a label to an issue."""
    _run_gh([
        "issue", "edit",
        str(issue_number),
        "--repo", repo,
        "--add-label", label,
    ])


def remove_label(repo: str, issue_number: int, label: str) -> None:
    """Remove a label from an issue."""
    _run_gh([
        "issue", "edit",
        str(issue_number),
        "--repo", repo,
        "--remove-label", label,
    ])


def post_comment(repo: str, issue_number: int, body: str) -> None:
    """Post a comment on an issue."""
    _run_gh([
        "issue", "comment",
        str(issue_number),
        "--repo", repo,
        "--body", body,
    ])


def create_pr(repo: str, title: str, body: str, head: str, base: str = "main") -> str:
    """Create a pull request and return its URL."""
    url = _run_gh([
        "pr", "create",
        "--repo", repo,
        "--title", title,
        "--body", body,
        "--head", head,
        "--base", base,
    ])
    return url


def create_labels(repo: str) -> None:
    """Ensure all harness labels exist in the repository."""
    for name, color, description in HARNESS_LABELS:
        _run_gh([
            "label", "create", name,
            "--repo", repo,
            "--color", color,
            "--description", description,
            "--force",
        ])


def get_harness_label(issue: dict) -> Optional[str]:
    """Extract the first ``harness:`` label from an issue dict, or None."""
    for label in issue.get("labels", []):
        label_name = label.get("name", "") if isinstance(label, dict) else str(label)
        if label_name.startswith("harness:"):
            return label_name
    return None


def transition_label(repo: str, issue_number: int, old_label: str, new_label: str) -> None:
    """Swap one harness label for another on an issue."""
    remove_label(repo, issue_number, old_label)
    add_label(repo, issue_number, new_label)
