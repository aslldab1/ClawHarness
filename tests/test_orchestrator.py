"""Tests for engine.orchestrator."""
from __future__ import annotations

import json
import pytest
from unittest.mock import MagicMock, patch
from pathlib import Path

from engine.orchestrator import Orchestrator, DispatchEntry, PLAN_REVIEW_COMMANDS


class TestDispatchEntry:
    def test_to_dict_minimal(self):
        e = DispatchEntry(repo="owner/repo", issue=42, action="llm_fallback")
        d = e.to_dict()
        assert d["repo"] == "owner/repo"
        assert d["issue"] == 42
        assert "skill" not in d  # None values excluded

    def test_to_dict_full(self):
        e = DispatchEntry(
            repo="owner/repo",
            issue=42,
            skill="generator",
            model="sonnet",
            branch="harness/issue-42",
            child_issue=91,
        )
        d = e.to_dict()
        assert d["skill"] == "generator"
        assert d["branch"] == "harness/issue-42"
        assert d["child_issue"] == 91


class TestParsePlanReview:
    def test_approve_plan(self):
        comments = [
            {"id": 1, "author": {"is_bot": False}, "body": "/approve-plan"},
        ]
        result = Orchestrator._parse_plan_review(comments, last_acked_id=None)
        assert result["command"] == "approve_plan"
        assert result["ack_comment_id"] == 1

    def test_skips_bot(self):
        comments = [
            {"id": 1, "author": {"is_bot": True}, "body": "/approve-plan"},
        ]
        result = Orchestrator._parse_plan_review(comments, last_acked_id=None)
        assert result["command"] is None

    def test_skips_acked(self):
        comments = [
            {"id": 1, "author": {"is_bot": False}, "body": "/approve-plan"},
        ]
        result = Orchestrator._parse_plan_review(comments, last_acked_id=1)
        assert result["command"] is None

    def test_no_command(self):
        comments = [
            {"id": 1, "author": {"is_bot": False}, "body": "looks good"},
        ]
        result = Orchestrator._parse_plan_review(comments, last_acked_id=None)
        assert result["command"] is None


class TestGetHarnessLabel:
    def test_finds_label(self):
        assert Orchestrator._get_harness_label(["bug", "harness:new"]) == "harness:new"

    def test_no_harness_label(self):
        assert Orchestrator._get_harness_label(["bug", "feature"]) is None

    def test_first_match(self):
        # Returns first harness label found
        result = Orchestrator._get_harness_label(
            ["harness:implementing", "harness:validating"]
        )
        assert result == "harness:implementing"


class TestOrchestratorProcessIssue:
    """Test _process_issue with mocked GitHub client."""

    def _make_orch(self, tmp_path: Path) -> Orchestrator:
        """Create an Orchestrator with mocked dependencies."""
        # Create minimal state rules
        rules_dir = tmp_path / "rules" / "state-transitions"
        rules_dir.mkdir(parents=True)

        (rules_dir / "validating.yaml").write_text(
            """
state: "harness:validating"
transitions:
  - name: evaluator_pass
    conditions:
      - field: "meta.evaluator_result"
        op: "=="
        value: "pass"
    actions:
      - type: set_label
        value: "harness:human-review"
  - name: evaluator_pending
    conditions:
      - field: "meta.evaluator_result"
        op: "in"
        value: ["pending", null]
    actions:
      - type: dispatch
        skill: evaluator
        model: sonnet
"""
        )

        orch = Orchestrator.__new__(Orchestrator)
        orch.repo = "owner/repo"
        orch.work_dir = str(tmp_path)
        orch.harness_dir = str(tmp_path)
        orch.gh = MagicMock(spec=["list_harness_issues", "get_latest_meta",
                                    "list_child_issues", "transition_label",
                                    "add_label", "add_comment", "list_comments"])
        orch.validator = MagicMock()
        orch.validator.validate_for_generator.return_value = MagicMock(
            passed=True, errors=()
        )
        from engine.state_engine import load_rules
        orch.rules = load_rules(rules_dir)
        return orch

    def test_skip_done_state(self, tmp_path):
        orch = self._make_orch(tmp_path)
        issue = {
            "number": 1,
            "title": "Test",
            "body": "",
            "labels": [{"name": "harness:done"}],
        }
        entries = orch._process_issue(issue)
        assert entries == []

    def test_validating_evaluator_pass(self, tmp_path):
        orch = self._make_orch(tmp_path)
        meta = MagicMock()
        meta.evaluator_result = "pass"
        meta.generator_attempts = 1
        meta.planner_reattempts = 0
        meta.last_fail_reason = None
        meta.needs_plan_review = False
        meta.last_acked_comment_id = None
        meta.reject_streak = 0
        orch.gh.get_latest_meta.return_value = meta
        orch.gh.list_child_issues.return_value = []

        issue = {
            "number": 42,
            "title": "Feature",
            "body": "something",
            "labels": [{"name": "harness:validating"}],
        }
        entries = orch._process_issue(issue)
        # Should have transitioned label (no dispatch entry for pass → human-review)
        orch.gh.transition_label.assert_called_once_with(
            42,
            from_label="harness:validating",
            to_label="harness:human-review",
        )
        assert entries == []

    def test_validating_evaluator_pending(self, tmp_path):
        orch = self._make_orch(tmp_path)
        meta = MagicMock()
        meta.evaluator_result = None
        meta.generator_attempts = 0
        meta.planner_reattempts = 0
        meta.last_fail_reason = None
        meta.needs_plan_review = False
        meta.last_acked_comment_id = None
        meta.reject_streak = 0
        orch.gh.get_latest_meta.return_value = meta
        orch.gh.list_child_issues.return_value = []

        issue = {
            "number": 42,
            "title": "Feature",
            "body": "something",
            "labels": [{"name": "harness:validating"}],
        }
        entries = orch._process_issue(issue)
        assert len(entries) == 1
        assert entries[0].skill == "evaluator"

    def test_no_rule_match_generates_fallback(self, tmp_path):
        orch = self._make_orch(tmp_path)
        orch.gh.get_latest_meta.return_value = None
        orch.gh.list_child_issues.return_value = []

        issue = {
            "number": 99,
            "title": "Unknown",
            "body": "",
            "labels": [{"name": "harness:planning"}],
        }
        entries = orch._process_issue(issue)
        assert len(entries) == 1
        assert entries[0].action == "llm_fallback"

    def test_contract_validation_blocks(self, tmp_path):
        orch = self._make_orch(tmp_path)
        orch.validator.validate_for_generator.return_value = MagicMock(
            passed=False, errors=("forbidden keyword",), error_summary="- forbidden keyword"
        )
        entry = orch._build_dispatch_entry(
            {"number": 50, "title": "验收 task", "body": ""},
            "generator",
            "sonnet",
        )
        assert entry is None
        orch.gh.add_label.assert_called_once()

    def test_child_issue_dispatch_uses_parent_branch(self, tmp_path):
        """Regression: child issues must set issue=parent, child_issue=child."""
        orch = self._make_orch(tmp_path)
        child_issue = {
            "number": 104,
            "title": "Subtask: clean up",
            "body": "## Harness Metadata\n- parent: #103\n\n## 任务描述\nClean up.\n## 验收标准\n- done → 验证: check",
            "labels": [{"name": "harness:implementing"}],
        }
        entry = orch._build_dispatch_entry(child_issue, "generator", "sonnet")
        assert entry is not None
        assert entry.issue == 103  # parent number
        assert entry.child_issue == 104  # child number
        assert entry.branch == "harness/issue-103"  # parent branch

    def test_parent_issue_dispatch_has_no_child_field(self, tmp_path):
        """Parent issues should not set child_issue."""
        orch = self._make_orch(tmp_path)
        parent_issue = {
            "number": 103,
            "title": "Main task",
            "body": "## 任务描述\nMain task.\n## 验收标准\n- done → 验证: check",
            "labels": [{"name": "harness:implementing"}],
        }
        entry = orch._build_dispatch_entry(parent_issue, "planner", "opus")
        assert entry is not None
        assert entry.issue == 103
        assert entry.child_issue is None
        assert entry.branch == "harness/issue-103"

    def test_run_deduplicates_dispatch_entries(self, tmp_path):
        """Regression: same child dispatched by both leaf rule and parent dispatch_children."""
        orch = self._make_orch(tmp_path)
        # Mock run to return two entries with same key
        entry = DispatchEntry(repo="owner/repo", issue=103, skill="generator", child_issue=104)
        orch._process_issue = lambda issue: [entry, entry]  # type: ignore[assignment]
        orch.gh.list_harness_issues.return_value = [{"number": 103}]
        queue = orch.run()
        assert len(queue) == 1

    def test_reopen_failed_children_actually_reopens_issue(self, tmp_path):
        """Regression (ISS-012): _reopen_failed_children must call reopen_issue,
        not just add a comment, otherwise validating⇄implementing infinite loops."""
        orch = self._make_orch(tmp_path)
        orch.gh = MagicMock(spec=[
            "list_child_issues", "reopen_issue", "add_comment",
        ])
        orch.gh.list_child_issues.return_value = [
            {"number": 201, "state": "CLOSED"},
            {"number": 202, "state": "OPEN"},
            {"number": 203, "state": "CLOSED"},
        ]
        orch._reopen_failed_children({"number": 100})
        # Both CLOSED children get reopened; the OPEN one is left alone.
        assert orch.gh.reopen_issue.call_count == 2
        orch.gh.reopen_issue.assert_any_call(201)
        orch.gh.reopen_issue.assert_any_call(203)
        assert orch.gh.add_comment.call_count == 2

    def test_write_dispatch_queue(self, tmp_path):
        orch = self._make_orch(tmp_path)
        queue = [
            DispatchEntry(repo="owner/repo", issue=42, skill="evaluator"),
        ]
        orch._write_dispatch_queue(queue)
        queue_path = tmp_path / "dispatch-queue.json"
        assert queue_path.exists()
        data = json.loads(queue_path.read_text())
        assert len(data) == 1
        assert data[0]["skill"] == "evaluator"
