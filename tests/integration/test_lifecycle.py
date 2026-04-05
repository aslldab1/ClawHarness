"""Full lifecycle integration tests for issue dispatch."""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from cli.patrol import dispatch_issue
from engine.coder_agent import CoderResult
from engine.models import Plan, Subtask
from engine.planner_agent import PlannerResult


@pytest.fixture()
def lifecycle_env(tmp_path: Path) -> dict:
    """Provide config, issues_dir, and tmp_path for lifecycle tests."""
    config = {
        "repo": "test-owner/test-repo",
        "label_prefix": "harness:",
        "notify": {"provider": "github"},
        "coder": {"codex_enabled": False},
    }
    issues_dir = tmp_path / ".harness" / "issues" / "99"
    issues_dir.mkdir(parents=True)
    return {
        "config": config,
        "issues_dir": issues_dir.parent,
        "issue_dir": issues_dir,
        "tmp_path": tmp_path,
    }


class TestFullLifecycle:
    """Tests that simulate the full Issue lifecycle."""

    @patch("cli.patrol.send")
    @patch("cli.patrol.post_comment")
    @patch("cli.patrol.transition_label")
    @patch("cli.patrol.invoke_planner")
    def test_new_issue_triggers_planning(
        self,
        mock_planner: MagicMock,
        mock_transition: MagicMock,
        mock_comment: MagicMock,
        mock_send: MagicMock,
        lifecycle_env: dict,
    ) -> None:
        """A harness:new issue invokes planner, transitions new->planning->plan-review."""
        subtask = Subtask(
            id="T1",
            title="Design cache interface",
            executor="claude",
            complexity="high",
            risk="medium",
            reason="Architecture",
            acceptance="Interface defined",
        )
        plan = Plan(
            issue=99,
            title="Add caching",
            subtasks=[subtask],
            created_at="2026-04-05T12:00:00",
        )
        mock_planner.return_value = PlannerResult(success=True, plan=plan)

        issue = {
            "number": 99,
            "title": "Add caching",
            "body": "We need a cache layer",
            "labels": [{"name": "harness:new"}],
        }

        dispatch_issue(
            issue=issue,
            config=lifecycle_env["config"],
            issues_dir=lifecycle_env["issues_dir"],
        )

        assert mock_transition.call_count == 2
        mock_transition.assert_any_call(
            "test-owner/test-repo", 99, "harness:new", "harness:planning"
        )
        mock_transition.assert_any_call(
            "test-owner/test-repo", 99, "harness:planning", "harness:plan-review"
        )

    @patch("cli.patrol.send")
    @patch("cli.patrol.transition_label")
    @patch("cli.patrol.get_harness_label", return_value="harness:implementing")
    @patch("cli.patrol.invoke_coder")
    def test_implementing_executes_subtasks(
        self,
        mock_coder: MagicMock,
        mock_get_label: MagicMock,
        mock_transition: MagicMock,
        mock_send: MagicMock,
        lifecycle_env: dict,
    ) -> None:
        """An implementing issue loads plan.json, runs coder, transitions to validating."""
        plan_data = {
            "issue": 99,
            "title": "Add caching",
            "subtasks": [
                {
                    "id": "T1",
                    "title": "Cache interface",
                    "executor": "claude",
                    "complexity": "high",
                    "risk": "medium",
                    "reason": "Architecture",
                    "depends_on": [],
                    "acceptance": "Done",
                }
            ],
            "created_at": "2026-04-05T12:00:00",
        }
        plan_path = lifecycle_env["issue_dir"] / "plan.json"
        plan_path.write_text(json.dumps(plan_data), encoding="utf-8")

        mock_coder.return_value = CoderResult(
            success=True, subtask_id="T1", executor="claude"
        )

        issue = {
            "number": 99,
            "title": "Add caching",
            "body": "",
            "labels": [{"name": "harness:implementing"}],
        }

        dispatch_issue(
            issue=issue,
            config=lifecycle_env["config"],
            issues_dir=lifecycle_env["issues_dir"],
        )

        mock_coder.assert_called_once()
        mock_transition.assert_any_call(
            "test-owner/test-repo", 99, "harness:implementing", "harness:validating"
        )

    @patch("cli.patrol.invoke_coder")
    @patch("cli.patrol.invoke_planner")
    def test_done_issue_noop(
        self,
        mock_planner: MagicMock,
        mock_coder: MagicMock,
        lifecycle_env: dict,
    ) -> None:
        """A harness:done issue does not invoke planner or coder."""
        issue = {
            "number": 99,
            "title": "Add caching",
            "body": "",
            "labels": [{"name": "harness:done"}],
        }

        dispatch_issue(
            issue=issue,
            config=lifecycle_env["config"],
            issues_dir=lifecycle_env["issues_dir"],
        )

        mock_planner.assert_not_called()
        mock_coder.assert_not_called()

    @patch("cli.patrol.send")
    @patch("cli.patrol.post_comment")
    @patch("cli.patrol.transition_label")
    @patch("cli.patrol.invoke_planner")
    def test_planner_failure_triggers_blocked(
        self,
        mock_planner: MagicMock,
        mock_transition: MagicMock,
        mock_comment: MagicMock,
        mock_send: MagicMock,
        lifecycle_env: dict,
    ) -> None:
        """When planner fails, issue transitions to harness:blocked."""
        mock_planner.return_value = PlannerResult(
            success=False, error="Rate limited"
        )

        issue = {
            "number": 99,
            "title": "Add caching",
            "body": "",
            "labels": [{"name": "harness:new"}],
        }

        dispatch_issue(
            issue=issue,
            config=lifecycle_env["config"],
            issues_dir=lifecycle_env["issues_dir"],
        )

        mock_transition.assert_any_call(
            "test-owner/test-repo", 99, "harness:planning", "harness:blocked"
        )
