"""Orchestrate L1→L2→L3 validation pipeline."""
from __future__ import annotations

from pathlib import Path

from engine.models import ValidationReport
from engine.rule_executor import LLMCallback, execute_rule
from engine.rule_loader import load_rules_from_dirs


def run_validation(
    *,
    rules_dirs: list[Path | str],
    diff_text: str = "",
    llm_callback: LLMCallback | None = None,
    timeout: int = 120,
) -> ValidationReport:
    """Load rules from directories and execute them in layer order (L1->L2->L3).

    Returns a ValidationReport with all results.
    """
    rules = load_rules_from_dirs(rules_dirs)
    results = []

    for rule in rules:
        result = execute_rule(
            rule,
            diff_text=diff_text,
            llm_callback=llm_callback,
            timeout=timeout,
        )
        results.append(result)

    return ValidationReport(results=results)


def format_report_markdown(report: ValidationReport) -> str:
    """Format a ValidationReport as a Markdown comment for GitHub PR."""
    status = "PASS" if report.overall_passed else "FAIL"
    emoji = "✅" if report.overall_passed else "❌"

    lines = [
        "【VALIDATOR】验收报告",
        "",
        f"## 结论: {emoji} {status} ({report.pass_count}/{report.total_count} 通过)",
        "",
        "| 层级 | 检查项 | 结果 | 耗时 | 备注 |",
        "|------|--------|------|------|------|",
    ]

    for r in report.results:
        result_emoji = "✅" if r.passed else ("⚠️" if r.severity != "required" else "❌")
        duration = f"{r.duration_s:.1f}s" if r.duration_s > 0 else "-"
        msg = r.message or ""
        if len(msg) > 60:
            msg = msg[:57] + "..."
        lines.append(f"| {r.layer} | {r.rule_name} | {result_emoji} | {duration} | {msg} |")

    if report.overall_passed:
        lines.append("")
        lines.append("→ 自动切换到 human-review，等待人工最终确认")
    else:
        lines.append("")
        lines.append("→ 自动退回 implementing，等待修复后重新验收")

    return "\n".join(lines)
