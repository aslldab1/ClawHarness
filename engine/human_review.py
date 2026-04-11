"""Slash command parser for harness:human-review state.

Parses `/approve`, `/reject`, `/replan` commands from issue comments and
produces a structured ReviewDecision that the orchestration skill applies
via `gh` CLI. All decision logic lives here (unit-tested); the skill only
executes the template bash for the returned command.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass

VALID_COMMANDS = ("/approve", "/reject", "/replan", "/approve-plan")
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


def parse_review_comments(
    comments: list[dict],
    *,
    last_acked_id: int | None,
    reject_streak: int,
) -> ReviewDecision:
    """Scan GitHub issue comments for a slash command from a collaborator.

    Walks comments in ascending id order, skipping any with id <= last_acked_id.
    Returns the first comment whose first line starts with a valid slash command.
    Invalid slashes, non-slash comments, and non-collaborator comments are skipped
    without consuming an ack (they'll be re-scanned on the next round).

    Applies the reject_streak escalation rule: if command is /reject and
    reject_streak >= REJECT_STREAK_ESCALATION_THRESHOLD, force-upgrade to /replan
    and set auto_escalated=True.
    """
    sorted_comments = sorted(comments, key=lambda c: int(c.get("id") or 0))

    for c in sorted_comments:
        comment_id = int(c.get("id") or 0)
        if last_acked_id is not None and comment_id <= last_acked_id:
            continue

        if not _is_from_collaborator(c):
            continue

        parsed = _parse_slash(c.get("body") or "")
        if parsed is None:
            continue

        command, reason = parsed

        escalated = False
        if command == "/reject" and reject_streak >= REJECT_STREAK_ESCALATION_THRESHOLD:
            command = "/replan"
            escalated = True

        new_streak = _next_reject_streak(command, reject_streak)
        return ReviewDecision(
            command=command,
            reason=reason,
            ack_comment_id=comment_id,
            new_reject_streak=new_streak,
            auto_escalated=escalated,
        )

    return ReviewDecision.noop()


def _is_from_collaborator(comment: dict) -> bool:
    """Only OWNER/MEMBER/COLLABORATOR authorAssociation counts; bots excluded."""
    author = comment.get("author") or {}
    if author.get("is_bot"):
        return False
    assoc = comment.get("authorAssociation") or ""
    return assoc in COLLABORATOR_ASSOCIATIONS


def _parse_slash(body: str) -> tuple[str, str | None] | None:
    """Return (command, reason) if body's first line is a valid slash command.

    Reason is the full body after the first-line slash token, trimmed and
    truncated to REASON_MAX_LEN chars with a truncation marker.
    """
    if not body:
        return None

    lines = body.splitlines()
    if not lines:
        return None

    first_line = lines[0].strip()
    if not first_line.startswith("/"):
        return None

    # Split first line into token + rest-of-first-line
    parts = first_line.split(None, 1)
    token = parts[0]
    if token not in VALID_COMMANDS:
        return None

    # Assemble reason = rest-of-first-line + subsequent lines
    rest_first = parts[1] if len(parts) > 1 else ""
    remaining = "\n".join(lines[1:])
    reason_parts = [p for p in (rest_first, remaining) if p]
    reason = "\n".join(reason_parts).strip()

    if not reason:
        return token, None

    if len(reason) > REASON_MAX_LEN:
        reason = reason[:REASON_MAX_LEN] + "...[truncated]"

    return token, reason


def _next_reject_streak(command: str, current: int) -> int:
    if command == "/reject":
        return current + 1
    # /approve and /replan both reset
    return 0


def _cli_parse(stdin_text: str) -> str:
    """Read stdin JSON payload, return decision JSON string.

    Input shape:
        {
            "comments": [<gh comment dict>, ...],
            "last_acked_id": int,
            "reject_streak": int
        }
    """
    payload = json.loads(stdin_text)
    raw_acked = payload.get("last_acked_id")
    last_acked_id = int(raw_acked) if raw_acked is not None else None
    decision = parse_review_comments(
        comments=payload.get("comments", []),
        last_acked_id=last_acked_id,
        reject_streak=int(payload.get("reject_streak", 0)),
    )
    return decision.to_json()


def main(argv: list[str] | None = None) -> int:
    import sys
    args = argv if argv is not None else sys.argv[1:]

    if not args or args[0] != "parse":
        print(
            "Usage: python3 -m engine.human_review parse < payload.json",
            file=sys.stderr,
        )
        return 2

    stdin_text = sys.stdin.read()
    print(_cli_parse(stdin_text))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
