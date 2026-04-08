"""Simple pipeline: run all rules and return a ValidationReport."""

from __future__ import annotations

from engine.models import RuleDefinition, ValidationReport
from engine.rule_executor import execute_rule


def validate(
    rules: list[RuleDefinition],
    *,
    diff: str | None = None,
    cwd: str | None = None,
) -> ValidationReport:
    """Execute all rules and return a ValidationReport.

    All layers are always executed regardless of failures.
    """
    results = [execute_rule(rule, diff=diff, cwd=cwd) for rule in rules]
    return ValidationReport(results=results)
