"""Tests for engine.human_review — slash command parser for harness:human-review."""
from __future__ import annotations

import pytest

from engine.human_review import ReviewDecision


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
