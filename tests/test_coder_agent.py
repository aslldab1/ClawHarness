"""Tests for engine.coder_agent with mocked subprocesses."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from engine.coder_agent import invoke_coder

WORK_DIR = Path("/tmp/test-work")


def test_claude_coder_success() -> None:
    """Claude executor returns success when _run_claude_code exits 0."""
    with patch(
        "engine.coder_agent._run_claude_code", return_value=(0, "DONE")
    ) as mock_claude:
        result = invoke_coder(
            subtask_id="T1",
            subtask_title="Implement feature",
            subtask_description="Add the widget module",
            acceptance="Tests pass",
            executor="claude",
            work_dir=WORK_DIR,
            branch="feat/T1",
        )

    assert result.success is True
    assert result.subtask_id == "T1"
    assert result.executor == "claude"
    assert result.error == ""
    mock_claude.assert_called_once()


def test_codex_coder_success() -> None:
    """Codex executor returns success when _run_codex exits 0."""
    with patch(
        "engine.coder_agent._run_codex", return_value=(0, "Done")
    ) as mock_codex:
        result = invoke_coder(
            subtask_id="T2",
            subtask_title="Write tests",
            subtask_description="Add unit tests for parser",
            acceptance="Coverage >= 80%",
            executor="codex",
            work_dir=WORK_DIR,
            branch="feat/T2",
        )

    assert result.success is True
    assert result.subtask_id == "T2"
    assert result.executor == "codex"
    assert result.error == ""
    mock_codex.assert_called_once()


def test_failure_returns_error() -> None:
    """Claude executor returns failure with error message on non-zero exit."""
    with patch(
        "engine.coder_agent._run_claude_code", return_value=(1, "Error: something broke")
    ):
        result = invoke_coder(
            subtask_id="T3",
            subtask_title="Fix bug",
            subtask_description="Resolve the crash in handler",
            acceptance="No crash on input X",
            executor="claude",
            work_dir=WORK_DIR,
            branch="fix/T3",
        )

    assert result.success is False
    assert result.subtask_id == "T3"
    assert result.executor == "claude"
    assert "Error" in result.error


def test_codex_fallback_to_claude() -> None:
    """When codex fails and fallback is enabled, claude is tried and succeeds."""
    with (
        patch(
            "engine.coder_agent._run_codex", return_value=(1, "codex failed")
        ) as mock_codex,
        patch(
            "engine.coder_agent._run_claude_code", return_value=(0, "ok")
        ) as mock_claude,
    ):
        result = invoke_coder(
            subtask_id="T4",
            subtask_title="Deploy config",
            subtask_description="Set up deployment configuration",
            acceptance="Config file valid",
            executor="codex",
            work_dir=WORK_DIR,
            branch="feat/T4",
            fallback_to_claude=True,
        )

    assert result.success is True
    assert result.subtask_id == "T4"
    assert result.executor == "claude"
    mock_codex.assert_called_once()
    mock_claude.assert_called_once()
