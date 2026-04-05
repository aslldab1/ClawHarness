"""Invoke Claude Code or Codex CLI for subtask implementation."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class CoderResult:
    """Result of a coder agent invocation."""

    success: bool
    subtask_id: str
    executor: str
    error: str = ""


_PROMPT_TEMPLATE_PATH = Path(__file__).resolve().parent.parent / "prompts" / "coder.md"


def _build_coder_prompt(
    *,
    subtask_id: str,
    subtask_title: str,
    subtask_description: str,
    acceptance: str,
    branch: str,
) -> str:
    """Build the full prompt by appending subtask details to the template."""
    template = _PROMPT_TEMPLATE_PATH.read_text()
    details = (
        f"\n---\n\n"
        f"## Subtask Details\n\n"
        f"- **ID**: {subtask_id}\n"
        f"- **Title**: {subtask_title}\n"
        f"- **Branch**: {branch}\n\n"
        f"### Description\n\n{subtask_description}\n\n"
        f"### Acceptance Criteria\n\n{acceptance}\n"
    )
    return template + details


def _run_claude_code(
    prompt: str, work_dir: Path, timeout: int = 600
) -> tuple[int, str]:
    """Run Claude Code CLI and return (returncode, output)."""
    proc = subprocess.run(
        ["claude", "-p", prompt, "--output-format", "text"],
        cwd=str(work_dir),
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    output = proc.stdout or proc.stderr or ""
    return proc.returncode, output


def _run_codex(
    prompt: str, work_dir: Path, timeout: int = 600
) -> tuple[int, str]:
    """Run Codex CLI and return (returncode, output)."""
    proc = subprocess.run(
        ["codex", "--quiet", "--prompt", prompt],
        cwd=str(work_dir),
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    output = proc.stdout or proc.stderr or ""
    return proc.returncode, output


def invoke_coder(
    *,
    subtask_id: str,
    subtask_title: str,
    subtask_description: str,
    acceptance: str,
    executor: str,
    work_dir: Path,
    branch: str,
    fallback_to_claude: bool = True,
    timeout: int = 600,
) -> CoderResult:
    """Invoke the appropriate coder agent for a subtask.

    Args:
        subtask_id: Unique identifier for the subtask.
        subtask_title: Human-readable title.
        subtask_description: Full description of what to implement.
        acceptance: Acceptance criteria text.
        executor: Either "claude" or "codex".
        work_dir: Working directory for the subprocess.
        branch: Git branch name for the subtask.
        fallback_to_claude: If True and codex fails, retry with claude.
        timeout: Subprocess timeout in seconds.

    Returns:
        CoderResult indicating success or failure.
    """
    if executor not in ("claude", "codex"):
        return CoderResult(
            success=False,
            subtask_id=subtask_id,
            executor=executor,
            error=f"Unknown executor: {executor}",
        )

    prompt = _build_coder_prompt(
        subtask_id=subtask_id,
        subtask_title=subtask_title,
        subtask_description=subtask_description,
        acceptance=acceptance,
        branch=branch,
    )

    if executor == "claude":
        returncode, output = _run_claude_code(prompt, work_dir, timeout)
        if returncode == 0:
            return CoderResult(
                success=True, subtask_id=subtask_id, executor="claude"
            )
        return CoderResult(
            success=False,
            subtask_id=subtask_id,
            executor="claude",
            error=output[:500],
        )

    # executor == "codex"
    returncode, output = _run_codex(prompt, work_dir, timeout)
    if returncode == 0:
        return CoderResult(
            success=True, subtask_id=subtask_id, executor="codex"
        )

    if fallback_to_claude:
        returncode, output = _run_claude_code(prompt, work_dir, timeout)
        if returncode == 0:
            return CoderResult(
                success=True, subtask_id=subtask_id, executor="claude"
            )
        return CoderResult(
            success=False,
            subtask_id=subtask_id,
            executor="claude",
            error=output[:500],
        )

    return CoderResult(
        success=False,
        subtask_id=subtask_id,
        executor="codex",
        error=output[:500],
    )
