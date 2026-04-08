"""Rule-related data models for ClawHarness."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Optional


@dataclass(frozen=True)
class RuleDefinition:
    """Definition of a validation rule loaded from YAML."""

    id: str
    layer: Literal["L1", "L2", "L3"]
    name: str
    severity: Literal["required", "recommended", "info"] = "required"
    rule_type: Literal["command", "grep", "llm"] = "command"
    enabled: bool = True

    # command-type fields
    command: Optional[str] = None
    pass_pattern: Optional[str] = None
    fail_message: Optional[str] = None

    # grep-type fields
    pattern: Optional[str] = None
    target: Optional[str] = None

    # llm-type fields
    prompt: Optional[str] = None
    context: tuple[str, ...] = field(default_factory=tuple)
    pass_criteria: Optional[str] = None
    fail_criteria: Optional[str] = None

    @staticmethod
    def from_dict(data: dict) -> RuleDefinition:
        """Create a RuleDefinition from a YAML-loaded dict.

        Note: YAML uses key ``type`` but the field is ``rule_type``.
        """
        context_raw = data.get("context", [])
        context_tuple: tuple[str, ...] = tuple(context_raw) if context_raw else ()

        return RuleDefinition(
            id=data["id"],
            layer=data["layer"],
            name=data["name"],
            severity=data.get("severity", "required"),
            rule_type=data.get("type", "command"),
            enabled=data.get("enabled", True),
            command=data.get("command"),
            pass_pattern=data.get("pass_pattern"),
            fail_message=data.get("fail_message"),
            pattern=data.get("pattern"),
            target=data.get("target"),
            prompt=data.get("prompt"),
            context=context_tuple,
            pass_criteria=data.get("pass_criteria"),
            fail_criteria=data.get("fail_criteria"),
        )

    @property
    def context_list(self) -> list[str]:
        """Return context as a list (convenience accessor)."""
        return list(self.context)


@dataclass(frozen=True)
class RuleResult:
    """Execution result of a single rule."""

    rule_id: str
    rule_name: str
    layer: Literal["L1", "L2", "L3"]
    severity: Literal["required", "recommended", "info"]
    passed: bool
    message: str
    details: Optional[str] = None


@dataclass
class ValidationReport:
    """Aggregated validation results across all rules."""

    results: list[RuleResult] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        """True only if all required rules pass."""
        return all(r.passed for r in self.results if r.severity == "required")

    @property
    def total(self) -> int:
        """Total number of results."""
        return len(self.results)

    @property
    def failed(self) -> int:
        """Number of failed results (any severity)."""
        return sum(1 for r in self.results if not r.passed)

    @property
    def warnings(self) -> int:
        """Number of failed recommended-severity rules."""
        return sum(1 for r in self.results if not r.passed and r.severity == "recommended")

    def to_markdown(self) -> str:
        """Return a formatted markdown report with tables per layer."""
        if not self.results:
            return "## Validation Report\n\nNo rules were evaluated.\n"

        overall = "PASS" if self.passed else "FAIL"
        lines: list[str] = [
            "## Validation Report",
            "",
            f"**Overall: {overall}**"
            f" | Total: {self.total} | Failed: {self.failed} | Warnings: {self.warnings}",
            "",
        ]

        # Group results by layer
        layers_order: list[Literal["L1", "L2", "L3"]] = ["L1", "L2", "L3"]
        layers: dict[str, list[RuleResult]] = {}
        for result in self.results:
            layers.setdefault(result.layer, []).append(result)

        for layer in layers_order:
            if layer not in layers:
                continue
            lines.append(f"### {layer}")
            lines.append("")
            lines.append("| Rule | Severity | Status | Message |")
            lines.append("|------|----------|--------|---------|")
            for r in layers[layer]:
                status = "PASS" if r.passed else "FAIL"
                lines.append(f"| {r.rule_name} | {r.severity} | {status} | {r.message} |")
            lines.append("")

        return "\n".join(lines)
