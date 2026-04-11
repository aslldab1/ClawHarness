"""Tests for engine.github_client — HarnessMeta and GitHubClient."""

from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest

from engine.github_client import GitHubClient, HarnessMeta


class TestHarnessMetaParse:
    def test_parse_full_meta(self):
        text = (
            "Some text\n"
            "<!-- harness:meta "
            '{"plan_completed_at": "2024-01-01T00:00:00Z", '
            '"needs_plan_review": true, '
            '"generator_attempts": 3, '
            '"planner_reattempts": 1, '
            '"evaluator_result": "PASS", '
            '"last_fail_reason": "lint errors", '
            '"reason": "initial plan"} '
            "-->\n"
        )
        meta = HarnessMeta.parse(text)
        assert meta is not None
        assert meta.plan_completed_at == "2024-01-01T00:00:00Z"
        assert meta.needs_plan_review is True
        assert meta.generator_attempts == 3
        assert meta.planner_reattempts == 1
        assert meta.evaluator_result == "PASS"
        assert meta.last_fail_reason == "lint errors"
        assert meta.reason == "initial plan"

    def test_parse_no_meta_returns_none(self):
        text = "Just a regular comment with no meta block."
        meta = HarnessMeta.parse(text)
        assert meta is None

    def test_parse_partial_fields_uses_defaults(self):
        text = '<!-- harness:meta {"generator_attempts": 2} -->'
        meta = HarnessMeta.parse(text)
        assert meta is not None
        assert meta.generator_attempts == 2
        assert meta.plan_completed_at is None
        assert meta.needs_plan_review is False
        assert meta.planner_reattempts == 0
        assert meta.evaluator_result is None
        assert meta.last_fail_reason is None
        assert meta.reason is None

    def test_parse_empty_json_object(self):
        text = "<!-- harness:meta {} -->"
        meta = HarnessMeta.parse(text)
        assert meta is not None
        assert meta.plan_completed_at is None
        assert meta.needs_plan_review is False
        assert meta.generator_attempts == 0
        assert meta.planner_reattempts == 0

    def test_parse_ignores_surrounding_text(self):
        text = "Some preamble\n<!-- harness:meta {} -->\nSome postamble"
        meta = HarnessMeta.parse(text)
        assert meta is not None


class TestHarnessMetaRender:
    def test_render_produces_html_comment(self):
        meta = HarnessMeta()
        rendered = meta.render()
        assert rendered.startswith("<!-- harness:meta ")
        assert rendered.endswith(" -->")

    def test_render_round_trip(self):
        meta = HarnessMeta(
            plan_completed_at="2024-06-01T12:00:00Z",
            needs_plan_review=True,
            generator_attempts=5,
            planner_reattempts=2,
            evaluator_result="FAIL",
            last_fail_reason="test failures",
            reason="blocked",
        )
        rendered = meta.render()
        parsed = HarnessMeta.parse(rendered)
        assert parsed is not None
        assert parsed.plan_completed_at == meta.plan_completed_at
        assert parsed.needs_plan_review == meta.needs_plan_review
        assert parsed.generator_attempts == meta.generator_attempts
        assert parsed.planner_reattempts == meta.planner_reattempts
        assert parsed.evaluator_result == meta.evaluator_result
        assert parsed.last_fail_reason == meta.last_fail_reason
        assert parsed.reason == meta.reason

    def test_render_defaults_round_trip(self):
        meta = HarnessMeta()
        rendered = meta.render()
        parsed = HarnessMeta.parse(rendered)
        assert parsed is not None
        assert parsed.plan_completed_at is None
        assert parsed.needs_plan_review is False
        assert parsed.generator_attempts == 0
        assert parsed.planner_reattempts == 0
        assert parsed.evaluator_result is None
        assert parsed.last_fail_reason is None
        assert parsed.reason is None


def _make_completed_process(stdout: str = "", returncode: int = 0) -> MagicMock:
    mock = MagicMock()
    mock.stdout = stdout
    mock.returncode = returncode
    return mock


class TestGitHubClientRun:
    def test_run_returns_stdout(self):
        client = GitHubClient(repo="owner/repo")
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = _make_completed_process(stdout="hello\n")
            result = client._run(["gh", "issue", "list"])
        assert result == "hello\n"

    def test_run_raises_on_nonzero_exit(self):
        client = GitHubClient(repo="owner/repo")
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = _make_completed_process(stdout="error", returncode=1)
            with pytest.raises(RuntimeError):
                client._run(["gh", "issue", "list"])


class TestGitHubClientListHarnessIssues:
    def test_list_harness_issues_returns_parsed_json(self):
        issues = [{"number": 1, "title": "Test", "labels": [{"name": "harness:new"}]}]
        client = GitHubClient(repo="owner/repo")
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = _make_completed_process(stdout=json.dumps(issues))
            result = client.list_harness_issues()
        assert result == issues

    def test_list_harness_issues_empty(self):
        client = GitHubClient(repo="owner/repo")
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = _make_completed_process(stdout="[]")
            result = client.list_harness_issues()
        assert result == []

    def test_list_harness_issues_queries_each_label_separately(self):
        """ISS-008 regression: must query per-label (OR), not comma-separated (AND)."""
        issue_new = [{"number": 1, "title": "New"}]
        issue_impl = [{"number": 2, "title": "Implementing"}]
        client = GitHubClient(repo="owner/repo")

        call_count = 0
        def side_effect(args, **kwargs):
            nonlocal call_count
            call_count += 1
            # Return different issues based on which label is being queried
            label_idx = args.index("--label") + 1 if "--label" in args else -1
            label_val = args[label_idx] if label_idx > 0 else ""
            if label_val == "harness:new":
                return _make_completed_process(stdout=json.dumps(issue_new))
            elif label_val == "harness:implementing":
                return _make_completed_process(stdout=json.dumps(issue_impl))
            return _make_completed_process(stdout="[]")

        with patch("subprocess.run", side_effect=side_effect):
            result = client.list_harness_issues()

        # Must make 6 separate calls (one per active label), not 1 comma-separated call
        assert call_count == 6
        numbers = {i["number"] for i in result}
        assert numbers == {1, 2}

    def test_list_harness_issues_deduplicates_by_number(self):
        """Same issue returned by multiple label queries should appear once."""
        shared_issue = [{"number": 5, "title": "Shared"}]
        client = GitHubClient(repo="owner/repo")
        with patch("subprocess.run") as mock_run:
            # Every label query returns the same issue
            mock_run.return_value = _make_completed_process(stdout=json.dumps(shared_issue))
            result = client.list_harness_issues()
        assert len(result) == 1
        assert result[0]["number"] == 5


class TestGitHubClientGetIssue:
    def test_get_issue_returns_dict(self):
        issue = {"number": 42, "title": "Fix bug", "body": "details"}
        client = GitHubClient(repo="owner/repo")
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = _make_completed_process(stdout=json.dumps(issue))
            result = client.get_issue(42)
        assert result == issue
        assert result["number"] == 42


class TestGitHubClientAddLabel:
    def test_add_label_calls_gh_with_correct_args(self):
        client = GitHubClient(repo="owner/repo")
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = _make_completed_process()
            client.add_label(10, "harness:planning")
        call_args = mock_run.call_args[0][0]
        assert "label" in " ".join(call_args) or "label" in str(call_args)
        assert "harness:planning" in call_args


class TestGitHubClientRemoveLabel:
    def test_remove_label_calls_gh_with_correct_args(self):
        client = GitHubClient(repo="owner/repo")
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = _make_completed_process()
            client.remove_label(10, "harness:new")
        call_args = mock_run.call_args[0][0]
        assert "harness:new" in call_args


class TestGitHubClientTransitionLabel:
    def test_transition_label_calls_remove_then_add(self):
        client = GitHubClient(repo="owner/repo")
        with (
            patch.object(client, "remove_label") as mock_remove,
            patch.object(client, "add_label") as mock_add,
        ):
            client.transition_label(5, from_label="harness:new", to_label="harness:planning")
        mock_remove.assert_called_once_with(5, "harness:new")
        mock_add.assert_called_once_with(5, "harness:planning")


class TestGitHubClientAddComment:
    def test_add_comment_passes_body(self):
        client = GitHubClient(repo="owner/repo")
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = _make_completed_process()
            client.add_comment(7, "This is a comment")
        call_args = mock_run.call_args[0][0]
        assert "This is a comment" in call_args


class TestGitHubClientListComments:
    def test_list_comments_returns_parsed_json(self):
        comments = [{"id": 1, "body": "First comment"}, {"id": 2, "body": "Second"}]
        # gh issue view --json comments returns {"comments": [...]}
        gh_response = {"comments": comments}
        client = GitHubClient(repo="owner/repo")
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = _make_completed_process(stdout=json.dumps(gh_response))
            result = client.list_comments(7)
        assert result == comments

    def test_list_comments_empty(self):
        gh_response = {"comments": []}
        client = GitHubClient(repo="owner/repo")
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = _make_completed_process(stdout=json.dumps(gh_response))
            result = client.list_comments(7)
        assert result == []


class TestGitHubClientGetLatestMeta:
    def test_get_latest_meta_returns_most_recent_meta(self):
        comments = [
            {"id": 1, "body": '<!-- harness:meta {"generator_attempts": 1} -->'},
            {"id": 2, "body": "No meta here"},
            {"id": 3, "body": '<!-- harness:meta {"generator_attempts": 2} -->'},
        ]
        client = GitHubClient(repo="owner/repo")
        with patch.object(client, "list_comments", return_value=comments):
            meta = client.get_latest_meta(1)
        assert meta is not None
        assert meta.generator_attempts == 2

    def test_get_latest_meta_returns_none_when_no_meta(self):
        comments = [{"id": 1, "body": "Just a comment"}, {"id": 2, "body": "Another"}]
        issue_no_meta = {"number": 1, "body": "No meta in body either"}
        client = GitHubClient(repo="owner/repo")
        with patch.object(client, "list_comments", return_value=comments), patch.object(
            client, "get_issue", return_value=issue_no_meta
        ):
            meta = client.get_latest_meta(1)
        assert meta is None

    def test_get_latest_meta_also_checks_issue_body(self):
        """get_latest_meta should check the issue body if no comment has meta."""
        issue = {"number": 1, "body": '<!-- harness:meta {"generator_attempts": 5} -->'}
        client = GitHubClient(repo="owner/repo")
        with patch.object(client, "list_comments", return_value=[]), patch.object(
            client, "get_issue", return_value=issue
        ):
            meta = client.get_latest_meta(1)
        assert meta is not None
        assert meta.generator_attempts == 5


class TestGitHubClientCreateChildIssue:
    def test_create_child_issue_returns_url(self):
        url = "https://github.com/owner/repo/issues/99"
        client = GitHubClient(repo="owner/repo")
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = _make_completed_process(stdout=url + "\n")
            result = client.create_child_issue(
                parent_number=1,
                title="Child task",
                body="- parent: #1\nDo the work",
                labels=["harness:new"],
            )
        assert result == url

    def test_create_child_issue_no_labels(self):
        url = "https://github.com/owner/repo/issues/100"
        client = GitHubClient(repo="owner/repo")
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = _make_completed_process(stdout=url + "\n")
            result = client.create_child_issue(
                parent_number=2,
                title="Child task 2",
                body="- parent: #2\nWork",
                labels=None,
            )
        assert result == url


class TestGitHubClientListChildIssues:
    def test_list_child_issues_filters_by_parent(self):
        all_issues = [
            {"number": 10, "body": "- parent: #1\nDo something"},
            {"number": 11, "body": "- parent: #2\nDo other"},
            {"number": 12, "body": "- parent: #1\nAnother child"},
            {"number": 13, "body": "Unrelated issue"},
        ]
        client = GitHubClient(repo="owner/repo")
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = _make_completed_process(stdout=json.dumps(all_issues))
            result = client.list_child_issues(parent_number=1)
        numbers = [i["number"] for i in result]
        assert 10 in numbers
        assert 12 in numbers
        assert 11 not in numbers
        assert 13 not in numbers

    def test_list_child_issues_empty(self):
        all_issues: list[dict] = []
        client = GitHubClient(repo="owner/repo")
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = _make_completed_process(stdout=json.dumps(all_issues))
            result = client.list_child_issues(parent_number=1)
        assert result == []


class TestGitHubClientCloseIssue:
    def test_close_issue_calls_gh(self):
        client = GitHubClient(repo="owner/repo")
        with patch("subprocess.run") as mock_run:
            mock_run.return_value = _make_completed_process()
            client.close_issue(42)
        call_args = mock_run.call_args[0][0]
        assert "close" in call_args or "state" in " ".join(call_args)


class TestHarnessMetaReviewFields:
    def test_parse_review_fields(self):
        text = (
            "<!-- harness:meta "
            '{"last_acked_comment_id": 12345, '
            '"reject_streak": 1, '
            '"human_feedback": "前端起不来", '
            '"action_taken": "reject", '
            '"auto_escalated": false} '
            "-->"
        )
        meta = HarnessMeta.parse(text)
        assert meta is not None
        assert meta.last_acked_comment_id == 12345
        assert meta.reject_streak == 1
        assert meta.human_feedback == "前端起不来"
        assert meta.action_taken == "reject"
        assert meta.auto_escalated is False

    def test_parse_review_fields_defaults(self):
        text = "<!-- harness:meta {} -->"
        meta = HarnessMeta.parse(text)
        assert meta is not None
        assert meta.last_acked_comment_id is None
        assert meta.reject_streak == 0
        assert meta.human_feedback is None
        assert meta.action_taken is None
        assert meta.auto_escalated is False

    def test_render_includes_review_fields(self):
        meta = HarnessMeta(
            last_acked_comment_id=999,
            reject_streak=2,
            human_feedback="test",
            action_taken="approve",
            auto_escalated=True,
        )
        rendered = meta.render()
        parsed = HarnessMeta.parse(rendered)
        assert parsed is not None
        assert parsed.last_acked_comment_id == 999
        assert parsed.reject_streak == 2
        assert parsed.human_feedback == "test"
        assert parsed.action_taken == "approve"
        assert parsed.auto_escalated is True
