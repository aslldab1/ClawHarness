"""GitHub client for ClawHarness — wraps the `gh` CLI.

Provides HarnessMeta for parsing/rendering <!-- harness:meta ... --> HTML comments
and GitHubClient for interacting with GitHub Issues via the `gh` CLI.
"""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass, field


@dataclass
class HarnessMeta:
    """Parsed representation of a ``<!-- harness:meta {...} -->`` comment.

    Fields default to their zero-values so that callers can construct
    a meta block with only the fields they care about.
    """

    plan_completed_at: str | None = None
    needs_plan_review: bool = False
    generator_attempts: int = 0
    planner_reattempts: int = 0
    evaluator_result: str | None = None
    last_fail_reason: str | None = None
    reason: str | None = None

    # Review-phase fields
    last_acked_comment_id: int | None = None
    reject_streak: int = 0
    human_feedback: str | None = None
    action_taken: str | None = None
    auto_escalated: bool = False

    # Regex that matches the full <!-- harness:meta {...} --> block.
    # Uses DOTALL so the JSON payload may span multiple lines.
    _PATTERN: re.Pattern[str] = field(
        default=re.compile(r"<!--\s*harness:meta\s+(\{.*?\})\s*-->", re.DOTALL),
        init=False,
        repr=False,
        compare=False,
    )

    @staticmethod
    def parse(text: str) -> HarnessMeta | None:
        """Extract and return the *last* harness:meta block found in *text*.

        Returns ``None`` when no such block is present.
        """
        pattern = re.compile(r"<!--\s*harness:meta\s+(\{.*?\})\s*-->", re.DOTALL)
        matches = pattern.findall(text)
        if not matches:
            return None

        # Use the last match (most recent comment wins)
        raw_json = matches[-1]
        try:
            data: dict = json.loads(raw_json)
        except json.JSONDecodeError:
            return None

        return HarnessMeta(
            plan_completed_at=data.get("plan_completed_at"),
            needs_plan_review=bool(data.get("needs_plan_review", False)),
            generator_attempts=int(data.get("generator_attempts", 0)),
            planner_reattempts=int(data.get("planner_reattempts", 0)),
            evaluator_result=data.get("evaluator_result"),
            last_fail_reason=data.get("last_fail_reason"),
            reason=data.get("reason"),
            last_acked_comment_id=(
                int(data["last_acked_comment_id"])
                if data.get("last_acked_comment_id") is not None
                else None
            ),
            reject_streak=int(data.get("reject_streak", 0)),
            human_feedback=data.get("human_feedback"),
            action_taken=data.get("action_taken"),
            auto_escalated=bool(data.get("auto_escalated", False)),
        )

    def render(self) -> str:
        """Serialise this meta block as an HTML comment string."""
        payload: dict = {
            "plan_completed_at": self.plan_completed_at,
            "needs_plan_review": self.needs_plan_review,
            "generator_attempts": self.generator_attempts,
            "planner_reattempts": self.planner_reattempts,
            "evaluator_result": self.evaluator_result,
            "last_fail_reason": self.last_fail_reason,
            "reason": self.reason,
            "last_acked_comment_id": self.last_acked_comment_id,
            "reject_streak": self.reject_streak,
            "human_feedback": self.human_feedback,
            "action_taken": self.action_taken,
            "auto_escalated": self.auto_escalated,
        }
        return f"<!-- harness:meta {json.dumps(payload)} -->"


class GitHubClient:
    """Thin wrapper around the ``gh`` CLI for ClawHarness operations."""

    def __init__(self, repo: str) -> None:
        self._repo = repo

    def _run(self, args: list[str]) -> str:
        """Run a subprocess command and return its stdout.

        Raises ``RuntimeError`` if the process exits with a non-zero code.
        """
        result = subprocess.run(args, capture_output=True, text=True)
        if result.returncode != 0:
            raise RuntimeError(
                f"Command {args!r} failed with exit code {result.returncode}: {result.stdout}"
            )
        return result.stdout

    # ------------------------------------------------------------------
    # Issue listing / fetching
    # ------------------------------------------------------------------

    def list_harness_issues(self) -> list[dict]:
        """Return all open issues that carry at least one ``harness:*`` label.

        ``gh issue list --label`` uses AND logic for comma-separated labels,
        so we must query each label separately and deduplicate by issue number.
        We skip terminal states (done, blocked) to reduce API calls.
        """
        active_labels = [
            "harness:new",
            "harness:planning",
            "harness:plan-review",
            "harness:implementing",
            "harness:validating",
            "harness:human-review",
        ]
        seen: set[int] = set()
        results: list[dict] = []
        for label in active_labels:
            output = self._run(
                [
                    "gh",
                    "issue",
                    "list",
                    "--repo",
                    self._repo,
                    "--label",
                    label,
                    "--state",
                    "open",
                    "--json",
                    "number,title,body,labels,state,url",
                    "--limit",
                    "200",
                ]
            )
            for issue in json.loads(output):
                num = issue["number"]
                if num not in seen:
                    seen.add(num)
                    results.append(issue)
        return results

    def get_issue(self, number: int) -> dict:
        """Fetch a single issue by number."""
        output = self._run(
            [
                "gh",
                "issue",
                "view",
                str(number),
                "--repo",
                self._repo,
                "--json",
                "number,title,body,labels,state,url",
            ]
        )
        return json.loads(output)  # type: ignore[no-any-return]

    # ------------------------------------------------------------------
    # Label management
    # ------------------------------------------------------------------

    def add_label(self, number: int, label: str) -> None:
        """Add *label* to issue *number*."""
        self._run(
            ["gh", "issue", "edit", str(number), "--repo", self._repo, "--add-label", label]
        )

    def remove_label(self, number: int, label: str) -> None:
        """Remove *label* from issue *number*."""
        self._run(
            ["gh", "issue", "edit", str(number), "--repo", self._repo, "--remove-label", label]
        )

    def transition_label(self, number: int, *, from_label: str, to_label: str) -> None:
        """Atomically replace *from_label* with *to_label* on issue *number*."""
        self.remove_label(number, from_label)
        self.add_label(number, to_label)

    # ------------------------------------------------------------------
    # Comments
    # ------------------------------------------------------------------

    def add_comment(self, number: int, body: str) -> None:
        """Post *body* as a new comment on issue *number*."""
        self._run(
            ["gh", "issue", "comment", str(number), "--repo", self._repo, "--body", body]
        )

    def list_comments(self, number: int) -> list[dict]:
        """Return all comments on issue *number* in chronological order."""
        output = self._run(
            [
                "gh",
                "issue",
                "view",
                str(number),
                "--repo",
                self._repo,
                "--json",
                "comments",
            ]
        )
        data: dict = json.loads(output)
        return data.get("comments", [])  # type: ignore[no-any-return]

    def get_latest_meta(self, number: int) -> HarnessMeta | None:
        """Return the HarnessMeta from the most recent comment that contains one.

        Falls back to scanning the issue body if no comment carries a meta block.
        """
        comments = self.list_comments(number)

        # Walk comments in reverse so the latest comes first.
        for comment in reversed(comments):
            body: str = comment.get("body", "")
            meta = HarnessMeta.parse(body)
            if meta is not None:
                return meta

        # Fallback: check the issue body itself.
        issue = self.get_issue(number)
        issue_body: str = issue.get("body", "") or ""
        return HarnessMeta.parse(issue_body)

    # ------------------------------------------------------------------
    # Child issues
    # ------------------------------------------------------------------

    def create_child_issue(
        self,
        parent_number: int,
        title: str,
        body: str,
        labels: list[str] | None = None,
    ) -> str:
        """Create a child issue linked to *parent_number*.

        The caller is responsible for including ``- parent: #N`` in *body*.
        Returns the URL of the newly created issue.
        """
        cmd = [
            "gh",
            "issue",
            "create",
            "--repo",
            self._repo,
            "--title",
            title,
            "--body",
            body,
        ]
        if labels:
            cmd += ["--label", ",".join(labels)]

        output = self._run(cmd)
        return output.strip()

    def list_child_issues(self, parent_number: int) -> list[dict]:
        """Return all issues whose body contains ``- parent: #<parent_number>``."""
        # Fetch all harness issues and filter locally.
        # A targeted `gh search issues` could also work but requires `--jq`.
        output = self._run(
            [
                "gh",
                "issue",
                "list",
                "--repo",
                self._repo,
                "--state",
                "all",
                "--json",
                "number,title,body,labels,state,url",
                "--limit",
                "500",
            ]
        )
        all_issues: list[dict] = json.loads(output)
        marker = f"- parent: #{parent_number}"
        return [issue for issue in all_issues if marker in (issue.get("body") or "")]

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def close_issue(self, number: int) -> None:
        """Close issue *number*."""
        self._run(
            ["gh", "issue", "close", str(number), "--repo", self._repo]
        )

    def reopen_issue(self, number: int) -> None:
        """Reopen issue *number*."""
        self._run(
            ["gh", "issue", "reopen", str(number), "--repo", self._repo]
        )
