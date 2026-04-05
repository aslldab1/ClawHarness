"""Planner agent — invokes Claude Code CLI to produce a Plan from a GitHub Issue."""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from engine.models import Plan


@dataclass(frozen=True)
class PlannerResult:
    """Result of a planner invocation."""

    success: bool
    plan: Optional[Plan] = None
    error: str = ""


_PROMPTS_DIR = Path(__file__).resolve().parent.parent / "prompts"


def _build_planner_prompt(
    issue_number: int,
    issue_title: str,
    issue_body: str,
    claude_md: str = "",
) -> str:
    """Read the planner template and append Issue details."""
    template_path = _PROMPTS_DIR / "planner.md"
    template = template_path.read_text(encoding="utf-8")

    parts = [template.rstrip()]

    if claude_md:
        parts.append("\n\n## Project Context (CLAUDE.md)\n\n" + claude_md)

    parts.append(
        f"\n\n## Issue #{issue_number}: {issue_title}\n\n{issue_body}"
    )

    return "\n".join(parts)


def _run_claude_code(
    prompt: str,
    work_dir: Path,
    timeout: int = 300,
) -> tuple[int, str]:
    """Run the ``claude`` CLI and return (returncode, stdout)."""
    result = subprocess.run(
        ["claude", "-p", prompt, "--output-format", "text"],
        capture_output=True,
        text=True,
        cwd=str(work_dir),
        timeout=timeout,
    )
    return result.returncode, result.stdout


def _extract_json(text: str) -> str:
    """Strip optional markdown fences (```json ... ```) from *text*."""
    pattern = re.compile(r"```(?:json)?\s*\n(.*?)```", re.DOTALL)
    match = pattern.search(text)
    if match:
        return match.group(1).strip()
    return text.strip()


def invoke_planner(
    repo: str,
    issue_number: int,
    issue_title: str,
    issue_body: str,
    work_dir: Path,
    claude_md: str = "",
    timeout: int = 300,
) -> PlannerResult:
    """Invoke the planner agent and return a :class:`PlannerResult`.

    Parameters
    ----------
    repo:
        Repository slug (e.g. ``owner/repo``).
    issue_number:
        GitHub issue number.
    issue_title:
        Title of the issue.
    issue_body:
        Body / description of the issue.
    work_dir:
        Directory where ``plan.json`` will be written.
    claude_md:
        Optional project-level CLAUDE.md content for context.
    timeout:
        Subprocess timeout in seconds.
    """
    prompt = _build_planner_prompt(issue_number, issue_title, issue_body, claude_md)

    exit_code, stdout = _run_claude_code(prompt, work_dir, timeout=timeout)

    if exit_code != 0:
        return PlannerResult(success=False, error=f"claude exited with code {exit_code}: {stdout}")

    raw_json = _extract_json(stdout)

    try:
        data = json.loads(raw_json)
    except json.JSONDecodeError as exc:
        return PlannerResult(success=False, error=f"Failed to parse JSON: {exc}")

    # Ensure created_at is present
    if "created_at" not in data or data["created_at"] is None:
        data["created_at"] = datetime.now(tz=timezone.utc).isoformat()

    try:
        plan = Plan.model_validate(data)
    except Exception as exc:  # noqa: BLE001
        return PlannerResult(success=False, error=f"Plan validation failed: {exc}")

    plan_path = Path(work_dir) / "plan.json"
    plan_path.write_text(plan.model_dump_json(indent=2), encoding="utf-8")

    return PlannerResult(success=True, plan=plan)
