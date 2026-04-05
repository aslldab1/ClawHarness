"""Pydantic data models for ClawHarness."""

from datetime import datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, Field, field_validator


class Subtask(BaseModel):
    """A single subtask within a plan."""

    id: str
    title: str
    executor: Literal["claude", "codex"]
    complexity: str
    risk: str
    reason: str
    depends_on: list[str] = []
    acceptance: str


class Plan(BaseModel):
    """A decomposed plan for an issue."""

    issue: int
    title: str
    subtasks: list[Subtask]
    created_at: datetime


class SubtaskProgress(BaseModel):
    """Tracks execution progress of a single subtask."""

    id: str
    status: Literal["pending", "running", "done", "error"] = "pending"
    commit_sha: Optional[str] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    error: Optional[str] = None


class ValidationRound(BaseModel):
    """Result of one validation round."""

    round: int
    result: Literal["pass", "fail"]
    issues: list[str] = []
    at: datetime


VALID_PHASES = {
    "new",
    "planning",
    "plan-review",
    "implementing",
    "validating",
    "human-review",
    "done",
    "blocked",
}


class Progress(BaseModel):
    """Overall progress tracker for an issue."""

    issue: int
    phase: str
    locked_by: Optional[str] = None
    locked_at: Optional[datetime] = None
    heartbeat: Optional[datetime] = None
    attempt: int = 1
    max_attempts: int = 3
    subtasks: list[SubtaskProgress] = []
    validation_rounds: list[ValidationRound] = []

    @field_validator("phase")
    @classmethod
    def phase_must_be_valid(cls, v: str) -> str:
        if v not in VALID_PHASES:
            msg = f"Invalid phase '{v}'. Must be one of: {sorted(VALID_PHASES)}"
            raise ValueError(msg)
        return v

    def next_pending(self) -> Optional[SubtaskProgress]:
        """Return the first subtask with status 'pending', or None."""
        for st in self.subtasks:
            if st.status == "pending":
                return st
        return None


class RuleDefinition(BaseModel):
    """Definition of a validation rule (L1/L2/L3)."""

    id: str
    layer: Literal["L1", "L2", "L3"]
    name: str
    severity: Literal["required", "recommended", "info"] = "required"
    type: Literal["command", "grep", "llm"]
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
    context: List[str] = Field(default_factory=list)
    pass_criteria: Optional[str] = None
    fail_criteria: Optional[str] = None

    # metadata
    added_by: Optional[str] = None
    added_at: Optional[str] = None
    reason: Optional[str] = None


class RuleResult(BaseModel):
    """Result of executing a single rule."""

    rule_id: str
    rule_name: str
    layer: Literal["L1", "L2", "L3"]
    passed: bool
    severity: Literal["required", "recommended", "info"] = "required"
    message: str = ""
    duration_s: float = 0.0


class ValidationReport(BaseModel):
    """Aggregated validation report."""

    results: list[RuleResult]

    @property
    def overall_passed(self) -> bool:
        """Pass only if no required rule failed."""
        return all(r.passed for r in self.results if r.severity == "required")

    @property
    def pass_count(self) -> int:
        return sum(1 for r in self.results if r.passed)

    @property
    def total_count(self) -> int:
        return len(self.results)
