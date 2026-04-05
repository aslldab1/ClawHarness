"""Tests for engine.models."""

from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from engine.models import (
    Plan,
    Progress,
    RuleDefinition,
    RuleResult,
    Subtask,
    SubtaskProgress,
    ValidationReport,
)


class TestSubtask:
    def test_minimal(self):
        st = Subtask(
            id="s1",
            title="Do thing",
            executor="claude",
            complexity="low",
            risk="low",
            reason="needed",
            acceptance="it works",
        )
        assert st.id == "s1"
        assert st.depends_on == []

    def test_invalid_executor_rejected(self):
        with pytest.raises(ValidationError):
            Subtask(
                id="s1",
                title="Do thing",
                executor="gpt",
                complexity="low",
                risk="low",
                reason="needed",
                acceptance="it works",
            )

    def test_full_subtask(self):
        st = Subtask(
            id="s2",
            title="Build API",
            executor="codex",
            complexity="high",
            risk="medium",
            reason="core feature",
            depends_on=["s1"],
            acceptance="tests pass",
        )
        assert st.executor == "codex"
        assert st.depends_on == ["s1"]


class TestPlan:
    def test_create_plan(self):
        now = datetime.now(tz=timezone.utc)
        plan = Plan(
            issue=42,
            title="Implement feature X",
            subtasks=[
                Subtask(
                    id="s1",
                    title="Design",
                    executor="claude",
                    complexity="medium",
                    risk="low",
                    reason="needed",
                    acceptance="doc produced",
                ),
            ],
            created_at=now,
        )
        assert plan.issue == 42
        assert len(plan.subtasks) == 1


class TestProgress:
    def test_create_progress(self):
        p = Progress(issue=1, phase="new")
        assert p.attempt == 1
        assert p.max_attempts == 3
        assert p.subtasks == []

    def test_next_pending(self):
        p = Progress(
            issue=1,
            phase="implementing",
            subtasks=[
                SubtaskProgress(id="s1", status="done"),
                SubtaskProgress(id="s2", status="pending"),
                SubtaskProgress(id="s3", status="pending"),
            ],
        )
        nxt = p.next_pending()
        assert nxt is not None
        assert nxt.id == "s2"

    def test_next_pending_none_when_all_done(self):
        p = Progress(
            issue=1,
            phase="implementing",
            subtasks=[
                SubtaskProgress(id="s1", status="done"),
                SubtaskProgress(id="s2", status="done"),
            ],
        )
        assert p.next_pending() is None

    def test_invalid_phase_rejected(self):
        with pytest.raises(ValidationError):
            Progress(issue=1, phase="nonexistent")


class TestRuleDefinition:
    def test_command_rule(self):
        rule = RuleDefinition(
            id="r1",
            layer="L1",
            name="lint check",
            type="command",
            command="ruff check .",
            pass_pattern="All checks passed",
            fail_message="Lint failed",
        )
        assert rule.enabled is True
        assert rule.severity == "required"

    def test_llm_rule(self):
        rule = RuleDefinition(
            id="r2",
            layer="L3",
            name="code review",
            severity="recommended",
            type="llm",
            prompt="Review this code",
            pass_criteria="no critical issues",
        )
        assert rule.layer == "L3"
        assert rule.severity == "recommended"

    def test_invalid_type_rejected(self):
        with pytest.raises(ValidationError):
            RuleDefinition(
                id="r3",
                layer="L1",
                name="bad rule",
                type="magic",
            )

    def test_disabled_rule(self):
        rule = RuleDefinition(
            id="r4",
            layer="L2",
            name="optional check",
            type="grep",
            enabled=False,
            pattern="TODO",
            target="src/",
        )
        assert rule.enabled is False


class TestValidationReport:
    def test_overall_pass(self):
        report = ValidationReport(
            results=[
                RuleResult(rule_id="r1", rule_name="lint", layer="L1", passed=True),
                RuleResult(rule_id="r2", rule_name="test", layer="L2", passed=True),
            ]
        )
        assert report.overall_passed is True
        assert report.pass_count == 2
        assert report.total_count == 2

    def test_overall_fail_on_required(self):
        report = ValidationReport(
            results=[
                RuleResult(rule_id="r1", rule_name="lint", layer="L1", passed=True, severity="required"),
                RuleResult(rule_id="r2", rule_name="test", layer="L2", passed=False, severity="required"),
            ]
        )
        assert report.overall_passed is False
        assert report.pass_count == 1

    def test_recommended_fail_does_not_block(self):
        report = ValidationReport(
            results=[
                RuleResult(rule_id="r1", rule_name="lint", layer="L1", passed=True, severity="required"),
                RuleResult(rule_id="r2", rule_name="style", layer="L2", passed=False, severity="recommended"),
            ]
        )
        assert report.overall_passed is True
        assert report.pass_count == 1
        assert report.total_count == 2
