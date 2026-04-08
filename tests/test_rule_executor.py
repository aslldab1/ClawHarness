"""Tests for engine.rule_executor — TDD-first rewrite."""

from __future__ import annotations

import subprocess
from unittest.mock import MagicMock, patch

import pytest

from engine.models import RuleDefinition
from engine.rule_executor import execute_rule


# ── helpers ─────────────────────────────────────────────────────────────────


def _make_rule(**overrides) -> RuleDefinition:
    """Create a RuleDefinition via from_dict with sensible defaults."""
    defaults = {
        "id": "R-TEST",
        "layer": "L1",
        "name": "test rule",
        "type": "command",
        "severity": "required",
    }
    defaults.update(overrides)
    return RuleDefinition.from_dict(defaults)


# ── command rules ────────────────────────────────────────────────────────────


class TestCommandRule:
    def test_pass_on_zero_exit_code(self):
        rule = _make_rule(command="echo hello")
        mock_proc = MagicMock()
        mock_proc.returncode = 0
        mock_proc.stdout = "hello\n"

        with patch("engine.rule_executor.subprocess.run", return_value=mock_proc):
            result = execute_rule(rule)

        assert result.passed is True
        assert result.rule_id == "R-TEST"

    def test_fail_on_nonzero_exit_code(self):
        rule = _make_rule(command="exit 1")
        mock_proc = MagicMock()
        mock_proc.returncode = 1
        mock_proc.stdout = "error output"

        with patch("engine.rule_executor.subprocess.run", return_value=mock_proc):
            result = execute_rule(rule)

        assert result.passed is False
        assert "Failed" in result.message or result.message  # any non-empty fail message

    def test_fail_uses_rule_fail_message(self):
        rule = _make_rule(command="exit 1", fail_message="Custom failure message")
        mock_proc = MagicMock()
        mock_proc.returncode = 1
        mock_proc.stdout = ""

        with patch("engine.rule_executor.subprocess.run", return_value=mock_proc):
            result = execute_rule(rule)

        assert result.passed is False
        assert result.message == "Custom failure message"

    def test_pass_pattern_matches(self):
        rule = _make_rule(command="echo hello", pass_pattern=r"hello")
        mock_proc = MagicMock()
        mock_proc.returncode = 0
        mock_proc.stdout = "hello world\n"

        with patch("engine.rule_executor.subprocess.run", return_value=mock_proc):
            result = execute_rule(rule)

        assert result.passed is True

    def test_pass_pattern_no_match_fails(self):
        rule = _make_rule(command="echo hello", pass_pattern=r"NOTFOUND")
        mock_proc = MagicMock()
        mock_proc.returncode = 0
        mock_proc.stdout = "hello world\n"

        with patch("engine.rule_executor.subprocess.run", return_value=mock_proc):
            result = execute_rule(rule)

        assert result.passed is False

    def test_timeout_returns_fail(self):
        rule = _make_rule(command="sleep 999")

        with patch(
            "engine.rule_executor.subprocess.run",
            side_effect=subprocess.TimeoutExpired(cmd="sleep 999", timeout=300),
        ):
            result = execute_rule(rule)

        assert result.passed is False
        assert "Timeout" in result.message or "timeout" in result.message.lower()

    def test_stdout_included_in_details_on_failure(self):
        rule = _make_rule(command="exit 1")
        mock_proc = MagicMock()
        mock_proc.returncode = 1
        mock_proc.stdout = "some output line\n"

        with patch("engine.rule_executor.subprocess.run", return_value=mock_proc):
            result = execute_rule(rule)

        assert result.passed is False
        # stdout should appear in details on failure
        assert result.details is not None
        assert "some output line" in result.details


# ── grep rules ───────────────────────────────────────────────────────────────


class TestGrepRule:
    def test_no_match_passes(self):
        """grep returncode 1 means no match — pattern not found, so PASS."""
        rule = _make_rule(type="grep", pattern=r"SECRET_KEY", target=".")
        mock_proc = MagicMock()
        mock_proc.returncode = 1  # grep: no match
        mock_proc.stdout = ""

        with patch("engine.rule_executor.subprocess.run", return_value=mock_proc):
            result = execute_rule(rule)

        assert result.passed is True

    def test_match_found_fails(self):
        """grep returncode 0 means match found — prohibited pattern, so FAIL."""
        rule = _make_rule(type="grep", pattern=r"SECRET_KEY", target=".")
        mock_proc = MagicMock()
        mock_proc.returncode = 0  # grep: match
        mock_proc.stdout = "src/config.py:SECRET_KEY=abc123"

        with patch("engine.rule_executor.subprocess.run", return_value=mock_proc):
            result = execute_rule(rule)

        assert result.passed is False

    def test_grep_details_truncated_to_500_chars(self):
        rule = _make_rule(type="grep", pattern=r"BAD", target=".")
        mock_proc = MagicMock()
        mock_proc.returncode = 0
        mock_proc.stdout = "x" * 600  # longer than 500 chars

        with patch("engine.rule_executor.subprocess.run", return_value=mock_proc):
            result = execute_rule(rule)

        assert result.passed is False
        assert result.details is not None
        assert len(result.details) <= 500

    def test_grep_timeout_returns_fail(self):
        rule = _make_rule(type="grep", pattern=r"BAD", target=".")

        with patch(
            "engine.rule_executor.subprocess.run",
            side_effect=subprocess.TimeoutExpired(cmd="grep", timeout=300),
        ):
            result = execute_rule(rule)

        assert result.passed is False


# ── llm rules ────────────────────────────────────────────────────────────────


class TestLlmRule:
    def test_pass_response(self):
        rule = _make_rule(
            type="llm",
            prompt="Review this diff",
            pass_criteria="No security issues",
            fail_criteria="Security issues found",
        )

        with patch("engine.rule_executor._call_llm", return_value="PASS all good"):
            result = execute_rule(rule, diff="+ some safe code")

        assert result.passed is True

    def test_fail_response(self):
        rule = _make_rule(
            type="llm",
            prompt="Review this diff",
        )

        with patch("engine.rule_executor._call_llm", return_value="FAIL found issues"):
            result = execute_rule(rule, diff="+ some bad code")

        assert result.passed is False

    def test_llm_timeout_returns_fail(self):
        rule = _make_rule(type="llm", prompt="Review this")

        with patch(
            "engine.rule_executor._call_llm",
            side_effect=subprocess.TimeoutExpired(cmd="claude", timeout=300),
        ):
            result = execute_rule(rule)

        assert result.passed is False

    def test_llm_file_not_found_returns_fail(self):
        rule = _make_rule(type="llm", prompt="Review this")

        with patch(
            "engine.rule_executor._call_llm",
            side_effect=FileNotFoundError("claude not found"),
        ):
            result = execute_rule(rule)

        assert result.passed is False


# ── unknown rule type ─────────────────────────────────────────────────────────


class TestUnknownRuleType:
    def test_unknown_type_returns_fail(self):
        # Bypass from_dict validation by constructing directly with a known type
        # then monkey-patch rule_type
        rule = _make_rule(type="command", command="echo x")
        # Use object.__setattr__ since RuleDefinition is frozen
        import dataclasses
        bad_rule = dataclasses.replace(rule)
        # We test via execute_rule internal dispatch by sneaking in an unknown type
        # The simplest approach: patch rule.rule_type
        mock_rule = MagicMock(spec=RuleDefinition)
        mock_rule.rule_type = "unknown_type"
        mock_rule.id = "R-BAD"
        mock_rule.name = "bad rule"
        mock_rule.layer = "L1"
        mock_rule.severity = "required"

        result = execute_rule(mock_rule)

        assert result.passed is False
