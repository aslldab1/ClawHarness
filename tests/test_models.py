"""Tests for engine.models — Rule-only data models."""

from __future__ import annotations

import pytest

from engine.models import (
    RuleDefinition,
    RuleResult,
    ValidationReport,
)


class TestRuleDefinitionFromDict:
    def test_command_rule_from_dict(self):
        data = {
            "id": "lint-check",
            "layer": "L1",
            "name": "Lint Check",
            "severity": "required",
            "type": "command",
            "command": "ruff check .",
            "pass_pattern": "All checks passed",
            "fail_message": "Lint failed",
        }
        rule = RuleDefinition.from_dict(data)
        assert rule.id == "lint-check"
        assert rule.layer == "L1"
        assert rule.name == "Lint Check"
        assert rule.severity == "required"
        assert rule.rule_type == "command"
        assert rule.command == "ruff check ."
        assert rule.pass_pattern == "All checks passed"
        assert rule.fail_message == "Lint failed"
        assert rule.enabled is True

    def test_grep_rule_from_dict(self):
        data = {
            "id": "no-todo",
            "layer": "L2",
            "name": "No TODO Comments",
            "type": "grep",
            "pattern": r"TODO|FIXME",
            "target": "src/",
        }
        rule = RuleDefinition.from_dict(data)
        assert rule.rule_type == "grep"
        assert rule.pattern == r"TODO|FIXME"
        assert rule.target == "src/"
        assert rule.severity == "required"  # default
        assert rule.enabled is True

    def test_llm_rule_from_dict(self):
        data = {
            "id": "code-review",
            "layer": "L3",
            "name": "LLM Code Review",
            "severity": "recommended",
            "type": "llm",
            "prompt": "Review this diff for issues",
            "context": ["diff", "readme"],
            "pass_criteria": "no critical issues",
            "fail_criteria": "security vulnerability found",
        }
        rule = RuleDefinition.from_dict(data)
        assert rule.rule_type == "llm"
        assert rule.layer == "L3"
        assert rule.severity == "recommended"
        assert rule.prompt == "Review this diff for issues"
        assert list(rule.context) == ["diff", "readme"]
        assert rule.pass_criteria == "no critical issues"
        assert rule.fail_criteria == "security vulnerability found"

    def test_default_enabled_true(self):
        data = {
            "id": "r1",
            "layer": "L1",
            "name": "Test Rule",
            "type": "command",
            "command": "pytest",
        }
        rule = RuleDefinition.from_dict(data)
        assert rule.enabled is True

    def test_disabled_rule(self):
        data = {
            "id": "r2",
            "layer": "L2",
            "name": "Optional Check",
            "type": "grep",
            "pattern": "TODO",
            "enabled": False,
        }
        rule = RuleDefinition.from_dict(data)
        assert rule.enabled is False

    def test_optional_fields_default_none(self):
        data = {
            "id": "minimal",
            "layer": "L1",
            "name": "Minimal Rule",
            "type": "command",
        }
        rule = RuleDefinition.from_dict(data)
        assert rule.command is None
        assert rule.pass_pattern is None
        assert rule.fail_message is None
        assert rule.pattern is None
        assert rule.target is None
        assert rule.prompt is None
        assert list(rule.context) == []
        assert rule.pass_criteria is None
        assert rule.fail_criteria is None

    def test_llm_rule_context_defaults_to_empty_list(self):
        data = {
            "id": "r3",
            "layer": "L3",
            "name": "LLM Rule No Context",
            "type": "llm",
            "prompt": "Check this",
        }
        rule = RuleDefinition.from_dict(data)
        assert list(rule.context) == []


class TestRuleDefinitionImmutable:
    def test_frozen_cannot_mutate(self):
        data = {
            "id": "r1",
            "layer": "L1",
            "name": "Frozen Rule",
            "type": "command",
        }
        rule = RuleDefinition.from_dict(data)
        with pytest.raises((AttributeError, TypeError)):
            rule.enabled = False  # type: ignore[misc]


class TestRuleResult:
    def test_passed_result(self):
        result = RuleResult(
            rule_id="lint-check",
            rule_name="Lint Check",
            layer="L1",
            severity="required",
            passed=True,
            message="All checks passed",
        )
        assert result.rule_id == "lint-check"
        assert result.passed is True
        assert result.details is None

    def test_failed_result(self):
        result = RuleResult(
            rule_id="test-run",
            rule_name="Test Run",
            layer="L2",
            severity="required",
            passed=False,
            message="5 tests failed",
            details="test_foo.py::test_bar FAILED",
        )
        assert result.passed is False
        assert result.details == "test_foo.py::test_bar FAILED"

    def test_result_is_frozen(self):
        result = RuleResult(
            rule_id="r1",
            rule_name="R1",
            layer="L1",
            severity="required",
            passed=True,
            message="ok",
        )
        with pytest.raises((AttributeError, TypeError)):
            result.passed = False  # type: ignore[misc]


class TestValidationReport:
    def test_all_pass(self):
        report = ValidationReport(
            results=[
                RuleResult(
                    rule_id="r1", rule_name="Lint",
                    layer="L1", severity="required",
                    passed=True, message="ok",
                ),
                RuleResult(
                    rule_id="r2", rule_name="Tests",
                    layer="L2", severity="required",
                    passed=True, message="ok",
                ),
            ]
        )
        assert report.passed is True
        assert report.total == 2
        assert report.failed == 0
        assert report.warnings == 0

    def test_required_fail_blocks(self):
        report = ValidationReport(
            results=[
                RuleResult(
                    rule_id="r1", rule_name="Lint",
                    layer="L1", severity="required",
                    passed=True, message="ok",
                ),
                RuleResult(
                    rule_id="r2", rule_name="Tests",
                    layer="L2", severity="required",
                    passed=False, message="fail",
                ),
            ]
        )
        assert report.passed is False
        assert report.failed == 1
        assert report.warnings == 0

    def test_recommended_fail_does_not_block(self):
        report = ValidationReport(
            results=[
                RuleResult(
                    rule_id="r1", rule_name="Lint",
                    layer="L1", severity="required",
                    passed=True, message="ok",
                ),
                RuleResult(
                    rule_id="r2", rule_name="Style",
                    layer="L2", severity="recommended",
                    passed=False, message="warn",
                ),
            ]
        )
        assert report.passed is True
        assert report.failed == 1
        assert report.warnings == 1

    def test_info_fail_does_not_block(self):
        report = ValidationReport(
            results=[
                RuleResult(
                    rule_id="r1", rule_name="Lint",
                    layer="L1", severity="required",
                    passed=True, message="ok",
                ),
                RuleResult(
                    rule_id="r2", rule_name="Info",
                    layer="L3", severity="info",
                    passed=False, message="fyi",
                ),
            ]
        )
        assert report.passed is True

    def test_total_count(self):
        report = ValidationReport(
            results=[
                RuleResult(
                    rule_id="r1", rule_name="R1",
                    layer="L1", severity="required",
                    passed=True, message="ok",
                ),
                RuleResult(
                    rule_id="r2", rule_name="R2",
                    layer="L2", severity="recommended",
                    passed=False, message="warn",
                ),
                RuleResult(
                    rule_id="r3", rule_name="R3",
                    layer="L3", severity="info",
                    passed=True, message="ok",
                ),
            ]
        )
        assert report.total == 3
        assert report.warnings == 1

    def test_to_markdown_contains_rule_names(self):
        report = ValidationReport(
            results=[
                RuleResult(
                    rule_id="lint", rule_name="Lint Check",
                    layer="L1", severity="required",
                    passed=True, message="passed",
                ),
                RuleResult(
                    rule_id="tests", rule_name="Test Run",
                    layer="L2", severity="required",
                    passed=False, message="5 failures",
                ),
            ]
        )
        md = report.to_markdown()
        assert "Lint Check" in md
        assert "Test Run" in md

    def test_to_markdown_has_layer_sections(self):
        report = ValidationReport(
            results=[
                RuleResult(
                    rule_id="r1", rule_name="Lint",
                    layer="L1", severity="required",
                    passed=True, message="ok",
                ),
                RuleResult(
                    rule_id="r2", rule_name="E2E",
                    layer="L2", severity="required",
                    passed=True, message="ok",
                ),
            ]
        )
        md = report.to_markdown()
        assert "L1" in md
        assert "L2" in md

    def test_to_markdown_shows_pass_fail_status(self):
        report = ValidationReport(
            results=[
                RuleResult(
                    rule_id="r1", rule_name="Lint",
                    layer="L1", severity="required",
                    passed=True, message="ok",
                ),
                RuleResult(
                    rule_id="r2", rule_name="Tests",
                    layer="L2", severity="required",
                    passed=False, message="fail",
                ),
            ]
        )
        md = report.to_markdown()
        assert "PASS" in md or "pass" in md.lower()
        assert "FAIL" in md or "fail" in md.lower()

    def test_empty_results(self):
        report = ValidationReport(results=[])
        assert report.passed is True
        assert report.total == 0
        assert report.failed == 0
        assert report.warnings == 0
        md = report.to_markdown()
        assert isinstance(md, str)
