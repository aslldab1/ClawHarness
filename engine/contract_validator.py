"""Contract validator for ClawHarness skill dispatch.

Validates that sub-issue content meets the contract requirements before
dispatching to Generator. Prevents ISS-006 class errors where Planner
creates evaluator/acceptance sub-issues that get incorrectly routed.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass(frozen=True)
class ContractResult:
    """Result of contract validation."""
    passed: bool
    errors: tuple[str, ...] = ()

    @property
    def error_summary(self) -> str:
        return "\n".join(f"- {e}" for e in self.errors)


class ContractValidator:
    """Validates sub-issue content before Generator dispatch."""

    FORBIDDEN_KEYWORDS: tuple[str, ...] = (
        "验收", "评测", "evaluator", "e2e test", "acceptance",
        "acceptance test", "验收测试", "端到端测试",
    )

    REQUIRED_SECTIONS: tuple[str, ...] = (
        "## 任务描述",
        "## 验收标准",
    )

    VAGUE_CRITERIA: tuple[str, ...] = (
        "功能正常", "页面美观", "用户体验好", "正常工作",
        "没有 bug", "性能良好", "代码质量好",
    )

    def validate_for_generator(self, title: str, body: str) -> ContractResult:
        """Validate a sub-issue before dispatching to Generator.

        Checks:
        1. Title does not contain forbidden keywords (evaluator/acceptance tasks)
        2. Body contains required sections
        3. Frontend tasks have design constraints
        4. Acceptance criteria are not vague
        """
        errors: list[str] = []

        # 1. Forbidden keywords in title (D-4 / ISS-006)
        title_lower = title.lower()
        for kw in self.FORBIDDEN_KEYWORDS:
            if kw in title_lower:
                errors.append(f"禁止创建验收类子 issue: title 包含 '{kw}'")
                break  # One error is enough

        # 2. Required sections
        for section in self.REQUIRED_SECTIONS:
            if section not in body:
                errors.append(f"缺少必需 section: {section}")

        # 3. Frontend design constraints
        # Accept any of: stitch_screens in metadata, 设计约束 section,
        # 执行上下文 section (contains design references), or Design Token mention.
        # ISS-011: Planner often uses 执行上下文 instead of explicit 设计约束.
        if "has_frontend: true" in body:
            has_design_info = any(
                kw in body
                for kw in (
                    "stitch_screens",
                    "设计约束",
                    "执行上下文",
                    "Design Token",
                    "开发任务包",
                )
            )
            if not has_design_info:
                errors.append("前端任务缺少设计约束 (stitch_screens/设计约束/执行上下文)")

        # 4. Vague acceptance criteria
        criteria_section = self._extract_section(body, "## 验收标准")
        for vague in self.VAGUE_CRITERIA:
            if vague in criteria_section:
                errors.append(f"验收标准过于模糊: '{vague}'")

        return ContractResult(
            passed=len(errors) == 0,
            errors=tuple(errors),
        )

    @staticmethod
    def _extract_section(body: str, header: str) -> str:
        """Extract text after a markdown header until the next header or end."""
        idx = body.find(header)
        if idx == -1:
            return ""
        start = idx + len(header)
        # Find next ## header
        next_header = body.find("\n## ", start)
        if next_header == -1:
            return body[start:]
        return body[start:next_header]
