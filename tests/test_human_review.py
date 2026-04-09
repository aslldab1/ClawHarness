"""Tests for engine.human_review — slash command parser for harness:human-review."""
from __future__ import annotations

import pytest

from engine.human_review import ReviewDecision
from engine.human_review import parse_review_comments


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
