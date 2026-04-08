"""Tests for the validate() pipeline in engine/validator.py."""

from __future__ import annotations

from unittest.mock import patch

from engine.models import RuleDefinition, RuleResult, ValidationReport
from engine.validator import validate

# ── helpers ───────────────────────────────────────────────────────────────────


def _make_rule(id: str, layer: str, **kw) -> RuleDefinition:
    """Build a RuleDefinition via from_dict for test convenience."""
    data = {"id": id, "layer": layer, "name": f"Rule {id}", **kw}
    return RuleDefinition.from_dict(data)


def _make_result(rule: RuleDefinition, *, passed: bool) -> RuleResult:
    return RuleResult(
        rule_id=rule.id,
        rule_name=rule.name,
        layer=rule.layer,
        severity=rule.severity,
        passed=passed,
        message="ok" if passed else "fail",
    )


# ── tests ─────────────────────────────────────────────────────────────────────


class TestValidateAllPass:
    def test_returns_validation_report(self):
        rules = [_make_rule("r1", "L1", type="command", severity="required")]
        result_obj = _make_result(rules[0], passed=True)

        with patch("engine.validator.execute_rule", return_value=result_obj):
            report = validate(rules)

        assert isinstance(report, ValidationReport)

    def test_all_rules_pass_report_passed_is_true(self):
        rules = [
            _make_rule("r1", "L1", type="command", severity="required"),
            _make_rule("r2", "L2", type="command", severity="required"),
            _make_rule("r3", "L3", type="command", severity="required"),
        ]
        side_effects = [_make_result(r, passed=True) for r in rules]

        with patch("engine.validator.execute_rule", side_effect=side_effects):
            report = validate(rules)

        assert report.passed is True
        assert report.total == 3

    def test_recommended_fail_does_not_block(self):
        rules = [_make_rule("r1", "L1", type="command", severity="recommended")]
        result_obj = _make_result(rules[0], passed=False)

        with patch("engine.validator.execute_rule", return_value=result_obj):
            report = validate(rules)

        assert report.passed is True


class TestValidateRequiredFail:
    def test_required_fail_makes_report_fail(self):
        rules = [_make_rule("r1", "L1", type="command", severity="required")]
        result_obj = _make_result(rules[0], passed=False)

        with patch("engine.validator.execute_rule", return_value=result_obj):
            report = validate(rules)

        assert report.passed is False

    def test_all_layers_run_even_when_required_rule_fails(self):
        rules = [
            _make_rule("r1", "L1", type="command", severity="required"),
            _make_rule("r2", "L2", type="command", severity="required"),
            _make_rule("r3", "L3", type="command", severity="required"),
        ]
        side_effects = [
            _make_result(rules[0], passed=False),  # L1 fails
            _make_result(rules[1], passed=True),
            _make_result(rules[2], passed=True),
        ]

        with patch("engine.validator.execute_rule", side_effect=side_effects) as mock_exec:
            report = validate(rules)

        assert report.passed is False
        assert report.total == 3
        assert mock_exec.call_count == 3


class TestValidateKwargPassthrough:
    def test_diff_passed_through_to_execute_rule(self):
        rules = [_make_rule("r1", "L1", type="command")]
        result_obj = _make_result(rules[0], passed=True)

        with patch("engine.validator.execute_rule", return_value=result_obj) as mock_exec:
            validate(rules, diff="my diff text")

        mock_exec.assert_called_once_with(rules[0], diff="my diff text", cwd=None)

    def test_cwd_passed_through_to_execute_rule(self):
        rules = [_make_rule("r1", "L1", type="command")]
        result_obj = _make_result(rules[0], passed=True)

        with patch("engine.validator.execute_rule", return_value=result_obj) as mock_exec:
            validate(rules, cwd="/tmp/project")

        mock_exec.assert_called_once_with(rules[0], diff=None, cwd="/tmp/project")

    def test_both_kwargs_passed_through(self):
        rules = [_make_rule("r1", "L1", type="command")]
        result_obj = _make_result(rules[0], passed=True)

        with patch("engine.validator.execute_rule", return_value=result_obj) as mock_exec:
            validate(rules, diff="diff text", cwd="/repo")

        mock_exec.assert_called_once_with(rules[0], diff="diff text", cwd="/repo")


class TestValidateEmptyRules:
    def test_empty_rules_returns_passed_report(self):
        with patch("engine.validator.execute_rule") as mock_exec:
            report = validate([])

        assert isinstance(report, ValidationReport)
        assert report.passed is True
        assert report.total == 0
        mock_exec.assert_not_called()


class TestValidateMarkdown:
    def test_to_markdown_contains_overall_pass(self):
        rules = [_make_rule("r1", "L1", type="command", severity="required")]
        result_obj = _make_result(rules[0], passed=True)

        with patch("engine.validator.execute_rule", return_value=result_obj):
            report = validate(rules)

        md = report.to_markdown()
        assert "PASS" in md
        assert "Validation Report" in md

    def test_to_markdown_contains_fail_when_required_fails(self):
        rules = [_make_rule("r1", "L1", type="command", severity="required")]
        result_obj = _make_result(rules[0], passed=False)

        with patch("engine.validator.execute_rule", return_value=result_obj):
            report = validate(rules)

        md = report.to_markdown()
        assert "FAIL" in md
        assert "L1" in md
