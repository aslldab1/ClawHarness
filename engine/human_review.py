"""Slash command parser for harness:human-review state.

Parses `/approve`, `/reject`, `/replan` commands from issue comments and
produces a structured ReviewDecision that the orchestration skill applies
via `gh` CLI. All decision logic lives here (unit-tested); the skill only
executes the template bash for the returned command.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass


VALID_COMMANDS = ("/approve", "/reject", "/replan")
REASON_MAX_LEN = 2000
REJECT_STREAK_ESCALATION_THRESHOLD = 2
COLLABORATOR_ASSOCIATIONS = frozenset({"OWNER", "MEMBER", "COLLABORATOR"})


@dataclass(frozen=True)
class ReviewDecision:
    """Structured result of parsing review comments.

    A "noop" decision (no new slash command found) is represented by
    ``command is None``. Callers should check this before acting.
    """

    command: str | None
    reason: str | None
    ack_comment_id: int | None
    new_reject_streak: int
    auto_escalated: bool

    @staticmethod
    def noop() -> ReviewDecision:
        return ReviewDecision(
            command=None,
            reason=None,
            ack_comment_id=None,
            new_reject_streak=0,
            auto_escalated=False,
        )

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)
