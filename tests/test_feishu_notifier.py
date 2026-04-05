"""Tests for engine.feishu_notifier."""
from __future__ import annotations

from unittest.mock import patch

from engine.feishu_notifier import (
    FeishuReply,
    format_plan_review_card,
    format_validation_report_card,
    parse_feishu_reply,
    send_feishu_notification,
)
from engine.notifier import Notification


def _make_notification() -> Notification:
    return Notification(
        issue=42,
        repo="owner/repo",
        title="Test Title",
        body="Test body message",
    )


class TestSendFeishuNotification:
    def test_sends_notification(self) -> None:
        n = _make_notification()
        with patch("engine.feishu_notifier._send_via_openclaw") as mock_send:
            result = send_feishu_notification(n)
        assert result is True
        mock_send.assert_called_once()

    def test_returns_false_on_failure(self) -> None:
        n = _make_notification()
        with patch(
            "engine.feishu_notifier._send_via_openclaw",
            side_effect=RuntimeError("failed"),
        ):
            result = send_feishu_notification(n)
        assert result is False


class TestFormatCards:
    def test_plan_review_card_has_approve_instruction(self) -> None:
        card = format_plan_review_card(
            issue_number=42,
            repo="owner/repo",
            subtask_count=5,
            plan_url="https://example.com/plan",
        )
        assert "approve" in card
        assert "#42" in card

    def test_validation_report_card_shows_pass_count(self) -> None:
        card = format_validation_report_card(
            issue_number=10,
            repo="owner/repo",
            passed=True,
            pass_count=8,
            total_count=8,
            pr_url="https://example.com/pr/1",
        )
        assert "8/8" in card
        assert "PASS" in card


class TestParseFeishuReply:
    def test_approve_reply(self) -> None:
        reply = parse_feishu_reply("approve")
        assert reply == FeishuReply(action="approve")

    def test_reject_reply(self) -> None:
        reply = parse_feishu_reply("reject 需求不明确")
        assert reply.action == "reject"
        assert reply.message == "需求不明确"

    def test_question_reply(self) -> None:
        reply = parse_feishu_reply("question 这个接口的入参是什么？")
        assert reply.action == "question"
        assert reply.message == "这个接口的入参是什么？"

    def test_pause_reply(self) -> None:
        reply = parse_feishu_reply("暂停")
        assert reply == FeishuReply(action="pause")

    def test_unknown_reply_defaults_to_comment(self) -> None:
        reply = parse_feishu_reply("看起来不错")
        assert reply.action == "comment"
        assert reply.message == "看起来不错"
