"""Execute validation rules: command, grep, llm types."""

from __future__ import annotations

import re
import subprocess
import time
from typing import Callable, Optional, Tuple

from engine.models import RuleDefinition, RuleResult

LLMCallback = Callable[[str, Optional[str]], Tuple[bool, str]]


def execute_command_rule(
    rule: RuleDefinition, *, timeout: int = 120
) -> RuleResult:
    start = time.monotonic()
    try:
        proc = subprocess.run(
            rule.command,
            shell=True,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return RuleResult(
            rule_id=rule.id,
            rule_name=rule.name,
            layer=rule.layer,
            passed=False,
            severity=rule.severity,
            message=f"Timeout after {timeout}s",
            duration_s=time.monotonic() - start,
        )
    duration = time.monotonic() - start
    output = proc.stdout + proc.stderr
    if proc.returncode != 0:
        msg = rule.fail_message or f"Exit code {proc.returncode}: {output[:500]}"
        return RuleResult(
            rule_id=rule.id,
            rule_name=rule.name,
            layer=rule.layer,
            passed=False,
            severity=rule.severity,
            message=msg,
            duration_s=duration,
        )
    if rule.pass_pattern and rule.pass_pattern not in output:
        msg = rule.fail_message or f"Pattern '{rule.pass_pattern}' not found in output"
        return RuleResult(
            rule_id=rule.id,
            rule_name=rule.name,
            layer=rule.layer,
            passed=False,
            severity=rule.severity,
            message=msg,
            duration_s=duration,
        )
    return RuleResult(
        rule_id=rule.id,
        rule_name=rule.name,
        layer=rule.layer,
        passed=True,
        severity=rule.severity,
        duration_s=duration,
    )


def execute_grep_rule(
    rule: RuleDefinition, *, diff_text: str = ""
) -> RuleResult:
    start = time.monotonic()
    if not diff_text:
        return RuleResult(
            rule_id=rule.id,
            rule_name=rule.name,
            layer=rule.layer,
            passed=True,
            severity=rule.severity,
            duration_s=time.monotonic() - start,
        )
    match = re.search(rule.pattern or "", diff_text)
    duration = time.monotonic() - start
    if match:
        return RuleResult(
            rule_id=rule.id,
            rule_name=rule.name,
            layer=rule.layer,
            passed=False,
            severity=rule.severity,
            message=f"Pattern matched: {match.group()!r}",
            duration_s=duration,
        )
    return RuleResult(
        rule_id=rule.id,
        rule_name=rule.name,
        layer=rule.layer,
        passed=True,
        severity=rule.severity,
        duration_s=duration,
    )


def execute_llm_rule(
    rule: RuleDefinition,
    *,
    llm_callback: LLMCallback | None = None,
    diff_text: str = "",
) -> RuleResult:
    start = time.monotonic()
    if llm_callback is None:
        return RuleResult(
            rule_id=rule.id,
            rule_name=rule.name,
            layer=rule.layer,
            passed=True,
            severity=rule.severity,
            message="Skipped: no LLM callback configured",
            duration_s=time.monotonic() - start,
        )
    prompt = rule.prompt or ""
    passed, message = llm_callback(prompt, rule.context)
    return RuleResult(
        rule_id=rule.id,
        rule_name=rule.name,
        layer=rule.layer,
        passed=passed,
        severity=rule.severity,
        message=message,
        duration_s=time.monotonic() - start,
    )


def execute_rule(
    rule: RuleDefinition,
    *,
    diff_text: str = "",
    llm_callback: LLMCallback | None = None,
    timeout: int = 120,
) -> RuleResult:
    if rule.type == "command":
        return execute_command_rule(rule, timeout=timeout)
    elif rule.type == "grep":
        return execute_grep_rule(rule, diff_text=diff_text)
    elif rule.type == "llm":
        return execute_llm_rule(
            rule, llm_callback=llm_callback, diff_text=diff_text
        )
    else:
        return RuleResult(
            rule_id=rule.id,
            rule_name=rule.name,
            layer=rule.layer,
            passed=False,
            severity=rule.severity,
            message=f"Unknown rule type: {rule.type}",
        )
