"""Tests for engine.rule_executor."""

from engine.models import RuleDefinition
from engine.rule_executor import (
    execute_command_rule,
    execute_grep_rule,
    execute_rule,
)


def _make_rule(**overrides) -> RuleDefinition:
    defaults = {
        "id": "R-TEST",
        "layer": "L1",
        "name": "test rule",
        "type": "command",
        "severity": "required",
    }
    defaults.update(overrides)
    return RuleDefinition(**defaults)


# ── TestExecuteCommandRule ───────────────────────────────────────────


class TestExecuteCommandRule:
    def test_passing_command(self):
        rule = _make_rule(command="echo hello")
        result = execute_command_rule(rule)
        assert result.passed is True
        assert result.duration_s > 0

    def test_failing_command_exit_code(self):
        rule = _make_rule(command="exit 1")
        result = execute_command_rule(rule)
        assert result.passed is False
        assert "Exit code 1" in result.message

    def test_command_with_pass_pattern_not_found(self):
        rule = _make_rule(command="echo hello", pass_pattern="NOTFOUND")
        result = execute_command_rule(rule)
        assert result.passed is False
        assert "NOTFOUND" in result.message

    def test_command_timeout(self):
        rule = _make_rule(command="sleep 10")
        result = execute_command_rule(rule, timeout=1)
        assert result.passed is False
        assert "Timeout" in result.message


# ── TestExecuteGrepRule ──────────────────────────────────────────────


class TestExecuteGrepRule:
    def test_grep_finds_match_fails(self):
        rule = _make_rule(type="grep", pattern=r"SECRET_KEY")
        result = execute_grep_rule(rule, diff_text="+ SECRET_KEY=abc123")
        assert result.passed is False
        assert "SECRET_KEY" in result.message

    def test_grep_no_match_passes(self):
        rule = _make_rule(type="grep", pattern=r"SECRET_KEY")
        result = execute_grep_rule(rule, diff_text="+ nothing special here")
        assert result.passed is True

    def test_grep_empty_diff(self):
        rule = _make_rule(type="grep", pattern=r"SECRET_KEY")
        result = execute_grep_rule(rule, diff_text="")
        assert result.passed is True


# ── TestExecuteRule ──────────────────────────────────────────────────


class TestExecuteRule:
    def test_dispatches_command(self):
        rule = _make_rule(command="echo dispatched")
        result = execute_rule(rule)
        assert result.passed is True

    def test_dispatches_grep(self):
        rule = _make_rule(type="grep", pattern=r"BAD")
        result = execute_rule(rule, diff_text="contains BAD stuff")
        assert result.passed is False

    def test_llm_rule_skipped_without_callback(self):
        rule = _make_rule(type="llm", prompt="review this")
        result = execute_rule(rule)
        assert result.passed is True
        assert "Skipped" in result.message
