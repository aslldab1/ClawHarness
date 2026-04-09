"""Tests for engine.human_review — slash command parser for harness:human-review."""
from __future__ import annotations

import json
import subprocess
import sys

from engine.human_review import ReviewDecision, parse_review_comments


def _comment(id: int, body: str, assoc: str = "OWNER") -> dict:
    """Build a minimal fake gh comment dict."""
    return {
        "id": id,
        "body": body,
        "authorAssociation": assoc,
        "author": {"login": "tester", "is_bot": False},
    }


class TestReviewDecision:
    def test_noop_decision(self):
        d = ReviewDecision.noop()
        assert d.command is None
        assert d.reason is None
        assert d.ack_comment_id is None
        assert d.new_reject_streak == 0
        assert d.auto_escalated is False

    def test_approve_decision(self):
        d = ReviewDecision(
            command="/approve",
            reason="looks good",
            ack_comment_id=42,
            new_reject_streak=0,
            auto_escalated=False,
        )
        assert d.command == "/approve"
        assert d.reason == "looks good"

    def test_to_json(self):
        d = ReviewDecision(
            command="/reject",
            reason="fix X",
            ack_comment_id=99,
            new_reject_streak=1,
            auto_escalated=False,
        )
        js = d.to_json()
        assert '"command": "/reject"' in js
        assert '"ack_comment_id": 99' in js


class TestParseBasic:
    def test_empty_comments_returns_noop(self):
        d = parse_review_comments([], last_acked_id=0, reject_streak=0)
        assert d.command is None
        assert d.ack_comment_id is None

    def test_recognise_approve(self):
        comments = [_comment(10, "/approve looks good")]
        d = parse_review_comments(comments, last_acked_id=0, reject_streak=0)
        assert d.command == "/approve"
        assert d.reason == "looks good"
        assert d.ack_comment_id == 10
        assert d.new_reject_streak == 0

    def test_recognise_reject(self):
        comments = [_comment(11, "/reject button still broken")]
        d = parse_review_comments(comments, last_acked_id=0, reject_streak=0)
        assert d.command == "/reject"
        assert d.reason == "button still broken"
        assert d.new_reject_streak == 1

    def test_recognise_replan(self):
        comments = [_comment(12, "/replan whole design is wrong")]
        d = parse_review_comments(comments, last_acked_id=0, reject_streak=0)
        assert d.command == "/replan"
        assert d.reason == "whole design is wrong"
        assert d.new_reject_streak == 0


class TestParseIdempotence:
    def test_skip_acked_comments(self):
        comments = [
            _comment(5, "/approve"),   # already acked
            _comment(10, "/reject later fix"),
        ]
        d = parse_review_comments(comments, last_acked_id=5, reject_streak=0)
        assert d.command == "/reject"
        assert d.ack_comment_id == 10

    def test_take_smallest_id_greater_than_ack(self):
        comments = [
            _comment(20, "/replan big redo"),
            _comment(15, "/reject small fix"),
            _comment(25, "/approve done"),
        ]
        # All three have id > 10, should pick id=15 (smallest unacked slash)
        d = parse_review_comments(comments, last_acked_id=10, reject_streak=0)
        assert d.command == "/reject"
        assert d.ack_comment_id == 15

    def test_noop_when_only_acked_comments(self):
        comments = [_comment(5, "/approve")]
        d = parse_review_comments(comments, last_acked_id=5, reject_streak=0)
        assert d.command is None


class TestParseAuthorFilter:
    def test_skip_non_collaborator(self):
        comments = [
            _comment(10, "/approve", assoc="NONE"),  # external user
            _comment(11, "/approve", assoc="FIRST_TIME_CONTRIBUTOR"),
            _comment(12, "/approve", assoc="OWNER"),
        ]
        d = parse_review_comments(comments, last_acked_id=0, reject_streak=0)
        assert d.command == "/approve"
        assert d.ack_comment_id == 12

    def test_skip_bot(self):
        bot_comment = {
            "id": 10,
            "body": "/approve",
            "authorAssociation": "MEMBER",
            "author": {"login": "github-actions", "is_bot": True},
        }
        d = parse_review_comments([bot_comment], last_acked_id=0, reject_streak=0)
        assert d.command is None

    def test_collaborator_association_accepted(self):
        for assoc in ("OWNER", "MEMBER", "COLLABORATOR"):
            c = _comment(10, "/approve", assoc=assoc)
            d = parse_review_comments([c], last_acked_id=0, reject_streak=0)
            assert d.command == "/approve", f"{assoc} should be accepted"


class TestParseInvalidSlash:
    def test_typo_slash_skipped(self):
        comments = [
            _comment(10, "/approv looks ok"),  # typo
            _comment(11, "/approve really"),
        ]
        d = parse_review_comments(comments, last_acked_id=0, reject_streak=0)
        assert d.command == "/approve"
        assert d.ack_comment_id == 11

    def test_non_slash_skipped(self):
        comments = [
            _comment(10, "looks ok, nothing to fix"),
            _comment(11, "/approve"),
        ]
        d = parse_review_comments(comments, last_acked_id=0, reject_streak=0)
        assert d.command == "/approve"
        assert d.ack_comment_id == 11

    def test_slash_not_on_first_line_skipped(self):
        comments = [_comment(10, "hi\n/approve")]
        d = parse_review_comments(comments, last_acked_id=0, reject_streak=0)
        assert d.command is None

    def test_slash_with_leading_whitespace_skipped(self):
        # Strict first-line check: "  /approve" after strip becomes "/approve"
        # Decision: we DO accept leading whitespace because strip() normalises it
        comments = [_comment(10, "  /approve  ")]
        d = parse_review_comments(comments, last_acked_id=0, reject_streak=0)
        assert d.command == "/approve"

    def test_empty_body_skipped(self):
        comments = [_comment(10, "")]
        d = parse_review_comments(comments, last_acked_id=0, reject_streak=0)
        assert d.command is None


class TestParseReasonTruncation:
    def test_reason_truncated_to_2000(self):
        long = "x" * 3000
        comments = [_comment(10, f"/replan {long}")]
        d = parse_review_comments(comments, last_acked_id=0, reject_streak=0)
        assert d.reason is not None
        assert len(d.reason) == 2000 + len("...[truncated]")
        assert d.reason.endswith("...[truncated]")

    def test_reason_under_limit_not_truncated(self):
        short = "x" * 500
        comments = [_comment(10, f"/replan {short}")]
        d = parse_review_comments(comments, last_acked_id=0, reject_streak=0)
        assert d.reason == short
        assert "truncated" not in (d.reason or "")

    def test_reason_multiline_preserved(self):
        body = "/replan first reason\nsecond line\nthird line"
        d = parse_review_comments([_comment(10, body)], last_acked_id=0, reject_streak=0)
        assert d.reason == "first reason\nsecond line\nthird line"

    def test_reason_empty_when_only_slash(self):
        d = parse_review_comments([_comment(10, "/approve")], last_acked_id=0, reject_streak=0)
        assert d.command == "/approve"
        assert d.reason is None


class TestParseRejectStreakEscalation:
    def test_reject_streak_increments(self):
        d = parse_review_comments(
            [_comment(10, "/reject fix X")],
            last_acked_id=0,
            reject_streak=0,
        )
        assert d.command == "/reject"
        assert d.new_reject_streak == 1
        assert d.auto_escalated is False

    def test_second_reject_increments_to_2(self):
        d = parse_review_comments(
            [_comment(10, "/reject still broken")],
            last_acked_id=0,
            reject_streak=1,
        )
        assert d.command == "/reject"
        assert d.new_reject_streak == 2
        assert d.auto_escalated is False

    def test_third_reject_escalates_to_replan(self):
        d = parse_review_comments(
            [_comment(10, "/reject still still broken")],
            last_acked_id=0,
            reject_streak=2,
        )
        assert d.command == "/replan"
        assert d.new_reject_streak == 0  # replan resets
        assert d.auto_escalated is True
        assert d.reason == "still still broken"

    def test_approve_resets_streak(self):
        d = parse_review_comments(
            [_comment(10, "/approve ok")],
            last_acked_id=0,
            reject_streak=5,
        )
        assert d.command == "/approve"
        assert d.new_reject_streak == 0

    def test_explicit_replan_resets_streak(self):
        d = parse_review_comments(
            [_comment(10, "/replan redo")],
            last_acked_id=0,
            reject_streak=1,
        )
        assert d.command == "/replan"
        assert d.new_reject_streak == 0
        assert d.auto_escalated is False  # explicit, not escalated


class TestCLI:
    def test_cli_parse_from_stdin_json(self):
        """CLI reads comments+context from stdin JSON, prints decision JSON."""
        input_payload = {
            "comments": [
                {
                    "id": 10,
                    "body": "/approve all good",
                    "authorAssociation": "OWNER",
                    "author": {"login": "me", "is_bot": False},
                }
            ],
            "last_acked_id": 0,
            "reject_streak": 0,
        }
        result = subprocess.run(
            [sys.executable, "-m", "engine.human_review", "parse"],
            input=json.dumps(input_payload),
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0
        out = json.loads(result.stdout.strip())
        assert out["command"] == "/approve"
        assert out["ack_comment_id"] == 10
        assert out["reason"] == "all good"

    def test_cli_noop_when_no_new_comments(self):
        input_payload = {
            "comments": [
                {
                    "id": 5,
                    "body": "/approve",
                    "authorAssociation": "OWNER",
                    "author": {"login": "me", "is_bot": False},
                }
            ],
            "last_acked_id": 5,
            "reject_streak": 0,
        }
        result = subprocess.run(
            [sys.executable, "-m", "engine.human_review", "parse"],
            input=json.dumps(input_payload),
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0
        out = json.loads(result.stdout.strip())
        assert out["command"] is None
