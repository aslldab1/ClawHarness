"""Execute validation rules: command, grep, and llm types."""

from __future__ import annotations

import os
import re
import subprocess

from engine.models import RuleDefinition, RuleResult

_TIMEOUT_SECONDS = int(os.environ.get("HARNESS_RULE_TIMEOUT", "300"))


# ── LLM helper ───────────────────────────────────────────────────────────────


def _call_llm(prompt: str) -> str:
    """Thin wrapper around `claude -p` — easy to mock in tests."""
    proc = subprocess.run(
        ["claude", "-p", prompt],
        capture_output=True,
        text=True,
        timeout=_TIMEOUT_SECONDS,
    )
    return proc.stdout.strip()


# ── internal handlers ─────────────────────────────────────────────────────────


def _execute_command(rule: RuleDefinition, *, cwd: str | None = None) -> RuleResult:
    """Run rule.command via subprocess.run(shell=True)."""
    try:
        proc = subprocess.run(
            rule.command,
            shell=True,
            capture_output=True,
            text=True,
            timeout=_TIMEOUT_SECONDS,
            cwd=cwd,
        )
    except subprocess.TimeoutExpired:
        return RuleResult(
            rule_id=rule.id,
            rule_name=rule.name,
            layer=rule.layer,
            severity=rule.severity,
            passed=False,
            message=f"Timeout after {_TIMEOUT_SECONDS}s",
        )

    if proc.returncode != 0:
        message = rule.fail_message or "Failed"
        return RuleResult(
            rule_id=rule.id,
            rule_name=rule.name,
            layer=rule.layer,
            severity=rule.severity,
            passed=False,
            message=message,
            details=proc.stdout if proc.stdout else None,
        )

    if rule.pass_pattern and not re.search(rule.pass_pattern, proc.stdout):
        message = rule.fail_message or "Failed"
        return RuleResult(
            rule_id=rule.id,
            rule_name=rule.name,
            layer=rule.layer,
            severity=rule.severity,
            passed=False,
            message=message,
            details=proc.stdout if proc.stdout else None,
        )

    return RuleResult(
        rule_id=rule.id,
        rule_name=rule.name,
        layer=rule.layer,
        severity=rule.severity,
        passed=True,
        message="Passed",
    )


def _execute_grep(rule: RuleDefinition, *, cwd: str | None = None) -> RuleResult:
    """Run grep -rn -E <pattern> <target>; match found = FAIL (prohibited pattern)."""
    target = rule.target or "."
    pattern = rule.pattern or ""

    try:
        proc = subprocess.run(
            ["grep", "-rn", "-E", pattern, target],
            capture_output=True,
            text=True,
            timeout=_TIMEOUT_SECONDS,
            cwd=cwd,
        )
    except subprocess.TimeoutExpired:
        return RuleResult(
            rule_id=rule.id,
            rule_name=rule.name,
            layer=rule.layer,
            severity=rule.severity,
            passed=False,
            message=f"Timeout after {_TIMEOUT_SECONDS}s",
        )

    if proc.returncode == 0:
        # match found — prohibited pattern detected → FAIL
        raw_details = proc.stdout
        details = raw_details[:500] if raw_details else None
        return RuleResult(
            rule_id=rule.id,
            rule_name=rule.name,
            layer=rule.layer,
            severity=rule.severity,
            passed=False,
            message=rule.fail_message or "Failed",
            details=details,
        )

    # returncode 1 → no match → PASS
    return RuleResult(
        rule_id=rule.id,
        rule_name=rule.name,
        layer=rule.layer,
        severity=rule.severity,
        passed=True,
        message="Passed",
    )


def _execute_llm(rule: RuleDefinition, *, diff: str | None = None) -> RuleResult:
    """Call _call_llm with a built prompt; PASS if response starts with 'PASS'."""
    parts: list[str] = []

    if rule.prompt:
        parts.append(rule.prompt)

    if diff:
        parts.append(f"\n\nDiff:\n{diff}")

    if rule.pass_criteria:
        parts.append(f"\n\nPass criteria: {rule.pass_criteria}")

    if rule.fail_criteria:
        parts.append(f"\nFail criteria: {rule.fail_criteria}")

    parts.append(
        '\n\nRespond with "PASS <reason>" if passing, or "FAIL <reason>" if failing.'
    )

    full_prompt = "".join(parts)

    try:
        response = _call_llm(full_prompt)
    except subprocess.TimeoutExpired:
        return RuleResult(
            rule_id=rule.id,
            rule_name=rule.name,
            layer=rule.layer,
            severity=rule.severity,
            passed=False,
            message=f"LLM timeout after {_TIMEOUT_SECONDS}s",
        )
    except FileNotFoundError:
        return RuleResult(
            rule_id=rule.id,
            rule_name=rule.name,
            layer=rule.layer,
            severity=rule.severity,
            passed=False,
            message="LLM executable not found (claude)",
        )

    passed = response.startswith("PASS")
    return RuleResult(
        rule_id=rule.id,
        rule_name=rule.name,
        layer=rule.layer,
        severity=rule.severity,
        passed=passed,
        message=response if response else ("Passed" if passed else "Failed"),
    )


# ── public API ────────────────────────────────────────────────────────────────


def execute_rule(
    rule: RuleDefinition,
    *,
    diff: str | None = None,
    cwd: str | None = None,
) -> RuleResult:
    """Dispatch to the appropriate executor based on rule.rule_type."""
    if rule.rule_type == "command":
        return _execute_command(rule, cwd=cwd)
    elif rule.rule_type == "grep":
        return _execute_grep(rule, cwd=cwd)
    elif rule.rule_type == "llm":
        return _execute_llm(rule, diff=diff)
    else:
        return RuleResult(
            rule_id=rule.id,
            rule_name=rule.name,
            layer=rule.layer,
            severity=rule.severity,
            passed=False,
            message=f"Unknown rule type: {rule.rule_type}",
        )
