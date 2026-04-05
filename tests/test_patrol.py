"""Tests for cli.patrol — cron-triggered patrol dispatcher."""
from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import yaml

from cli.patrol import dispatch_issue, run_patrol


class TestRunPatrol:
    """Tests for run_patrol()."""

    def test_loads_config_and_scans_issues(self, tmp_path: Path) -> None:
        """run_patrol loads config.yaml and dispatches every issue returned."""
        config = {"repo": "owner/repo"}
        config_path = tmp_path / "config.yaml"
        config_path.write_text(yaml.dump(config))

        fake_issue = {
            "number": 42,
            "title": "Add feature",
            "body": "Details",
            "labels": [{"name": "harness:new"}],
        }

        with (
            patch("cli.patrol.list_harness_issues", return_value=[fake_issue]) as mock_list,
            patch("cli.patrol.dispatch_issue") as mock_dispatch,
            patch("cli.patrol.try_acquire_lock", return_value=True),
            patch("cli.patrol.release_lock"),
        ):
            run_patrol(config_path=config_path)

            mock_list.assert_called_once_with("owner/repo")
            mock_dispatch.assert_called_once()
            _, kwargs = mock_dispatch.call_args
            assert kwargs["issue"] == fake_issue
            assert kwargs["config"] == config

    def test_skips_locked_issues(self, tmp_path: Path) -> None:
        """Issues that cannot be locked are silently skipped."""
        config = {"repo": "owner/repo"}
        config_path = tmp_path / "config.yaml"
        config_path.write_text(yaml.dump(config))

        fake_issue = {
            "number": 7,
            "title": "Locked",
            "body": "",
            "labels": [{"name": "harness:new"}],
        }

        with (
            patch("cli.patrol.list_harness_issues", return_value=[fake_issue]),
            patch("cli.patrol.try_acquire_lock", return_value=False),
            patch("cli.patrol.dispatch_issue") as mock_dispatch,
            patch("cli.patrol.release_lock"),
        ):
            run_patrol(config_path=config_path)
            mock_dispatch.assert_not_called()


class TestDispatchIssue:
    """Tests for dispatch_issue()."""

    def test_new_issue_triggers_planner(self, tmp_path: Path) -> None:
        """An issue with harness:new triggers the planner and transitions labels."""
        issue = {
            "number": 10,
            "title": "New feature",
            "body": "Please implement X",
            "labels": [{"name": "harness:new"}],
        }
        config = {"repo": "owner/repo"}
        issues_dir = tmp_path / "issues"

        mock_plan = MagicMock()
        mock_plan.subtasks = []

        mock_planner_result = MagicMock()
        mock_planner_result.success = True
        mock_planner_result.plan = mock_plan

        with (
            patch("cli.patrol.invoke_planner", return_value=mock_planner_result) as mock_invoke,
            patch("cli.patrol.post_comment"),
            patch("cli.patrol.send"),
            patch("cli.patrol.transition_label") as mock_transition,
        ):
            dispatch_issue(issue=issue, config=config, issues_dir=issues_dir)

            mock_invoke.assert_called_once()
            # First transition: new -> planning
            # Second transition: planning -> plan-review
            assert mock_transition.call_count == 2
            mock_transition.assert_any_call("owner/repo", 10, "harness:new", "harness:planning")
            mock_transition.assert_any_call("owner/repo", 10, "harness:planning", "harness:plan-review")

    def test_done_issue_is_skipped(self, tmp_path: Path) -> None:
        """An issue with harness:done does not trigger any agent."""
        issue = {
            "number": 99,
            "title": "Completed",
            "body": "",
            "labels": [{"name": "harness:done"}],
        }
        config = {"repo": "owner/repo"}
        issues_dir = tmp_path / "issues"

        with (
            patch("cli.patrol.invoke_planner") as mock_planner,
            patch("cli.patrol.invoke_coder") as mock_coder,
            patch("cli.patrol.run_validation") as mock_validate,
        ):
            dispatch_issue(issue=issue, config=config, issues_dir=issues_dir)

            mock_planner.assert_not_called()
            mock_coder.assert_not_called()
            mock_validate.assert_not_called()
