from __future__ import annotations

import json
from unittest.mock import patch

from cli.github_client import (
    HARNESS_LABELS,
    add_label,
    create_labels,
    get_harness_label,
    get_issue,
    list_harness_issues,
    post_comment,
    remove_label,
    transition_label,
)

REPO = "owner/repo"


class TestListHarnessIssues:
    @patch("cli.github_client._run_gh")
    def test_returns_issues(self, mock_run):
        issues = [
            {"number": 1, "title": "feat A", "labels": [{"name": "harness:new"}], "body": "desc"},
            {"number": 2, "title": "feat B", "labels": [{"name": "harness:planning"}], "body": "desc2"},
        ]
        mock_run.return_value = json.dumps(issues)

        result = list_harness_issues(REPO)

        assert result == issues
        mock_run.assert_called_once()
        args = mock_run.call_args[0][0]
        assert "issue" in args
        assert "--repo" in args

    @patch("cli.github_client._run_gh")
    def test_returns_empty_when_none(self, mock_run):
        mock_run.return_value = ""

        result = list_harness_issues(REPO)

        assert result == []


class TestGetIssue:
    @patch("cli.github_client._run_gh")
    def test_returns_issue_data(self, mock_run):
        issue = {"number": 42, "title": "bug", "labels": [{"name": "harness:new"}], "body": "details"}
        mock_run.return_value = json.dumps(issue)

        result = get_issue(REPO, 42)

        assert result == issue
        args = mock_run.call_args[0][0]
        assert "42" in args
        assert "--repo" in args


class TestAddLabel:
    @patch("cli.github_client._run_gh")
    def test_calls_gh_with_correct_args(self, mock_run):
        mock_run.return_value = ""

        add_label(REPO, 10, "harness:planning")

        args = mock_run.call_args[0][0]
        assert "issue" in args
        assert "edit" in args
        assert "--add-label" in args
        assert "harness:planning" in args
        assert "10" in args


class TestRemoveLabel:
    @patch("cli.github_client._run_gh")
    def test_calls_gh(self, mock_run):
        mock_run.return_value = ""

        remove_label(REPO, 10, "harness:new")

        args = mock_run.call_args[0][0]
        assert "--remove-label" in args
        assert "harness:new" in args


class TestPostComment:
    @patch("cli.github_client._run_gh")
    def test_calls_gh_with_comment(self, mock_run):
        mock_run.return_value = ""

        post_comment(REPO, 5, "Hello world")

        args = mock_run.call_args[0][0]
        assert "comment" in args
        assert "--body" in args
        assert "Hello world" in args


class TestCreateLabels:
    @patch("cli.github_client._run_gh")
    def test_calls_gh_for_each_label(self, mock_run):
        mock_run.return_value = ""

        create_labels(REPO)

        assert mock_run.call_count == len(HARNESS_LABELS)
        # Verify each call includes --force and the label name
        for i, (name, color, description) in enumerate(HARNESS_LABELS):
            args = mock_run.call_args_list[i][0][0]
            assert name in args
            assert "--force" in args
            assert color in args


class TestGetHarnessLabel:
    def test_extracts_harness_label(self):
        issue = {"labels": [{"name": "bug"}, {"name": "harness:new"}]}
        assert get_harness_label(issue) == "harness:new"

    def test_returns_none_when_no_harness_label(self):
        issue = {"labels": [{"name": "bug"}, {"name": "enhancement"}]}
        assert get_harness_label(issue) is None

    def test_returns_none_for_empty_labels(self):
        issue = {"labels": []}
        assert get_harness_label(issue) is None


class TestTransitionLabel:
    @patch("cli.github_client._run_gh")
    def test_removes_old_and_adds_new(self, mock_run):
        mock_run.return_value = ""

        transition_label(REPO, 7, "harness:new", "harness:planning")

        assert mock_run.call_count == 2
        # First call removes old label
        first_args = mock_run.call_args_list[0][0][0]
        assert "--remove-label" in first_args
        assert "harness:new" in first_args
        # Second call adds new label
        second_args = mock_run.call_args_list[1][0][0]
        assert "--add-label" in second_args
        assert "harness:planning" in second_args
