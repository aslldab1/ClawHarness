"""Feishu bidirectional notification via OpenClaw CLI."""
from __future__ import annotations

import subprocess
from dataclasses import dataclass

from engine.notifier import Notification


@dataclass(frozen=True)
class FeishuReply:
    """Parsed reply from a Feishu message."""
    action: str  # approve | reject | question | pause | comment
    message: str = ""


def _send_via_openclaw(text: str) -> None:
    """Send a message through OpenClaw's Feishu channel."""
    subprocess.run(
        ["openclaw", "notify", "--channel", "feishu", "--message", text],
        check=True,
        timeout=15,
    )


def send_feishu_notification(notification: Notification) -> bool:
    """Format and send a notification via Feishu. Returns True on success."""
    text = f"[{notification.title}] {notification.body}"
    try:
        _send_via_openclaw(text)
        return True
    except Exception:
        return False


def format_plan_review_card(
    issue_number: int,
    repo: str,
    subtask_count: int,
    plan_url: str,
) -> str:
    """Format a plan review card with approve/reject instructions."""
    return (
        f"📋 方案审批 #{issue_number} ({repo})\n"
        f"共 {subtask_count} 个子任务\n"
        f"详情: {plan_url}\n"
        f"\n"
        f"回复 approve 批准 | reject <原因> 退回"
    )


def format_validation_report_card(
    issue_number: int,
    repo: str,
    *,
    passed: bool,
    pass_count: int,
    total_count: int,
    pr_url: str,
) -> str:
    """Format a validation report card showing PASS/FAIL with counts."""
    status = "✅ PASS" if passed else "❌ FAIL"
    return (
        f"🔍 验收报告 #{issue_number} ({repo})\n"
        f"结果: {status} ({pass_count}/{total_count})\n"
        f"PR: {pr_url}"
    )


def parse_feishu_reply(text: str) -> FeishuReply:
    """Parse a Feishu reply into a structured FeishuReply."""
    stripped = text.strip()
    lower = stripped.lower()

    # approve
    if lower in ("approve", "批准", "通过"):
        return FeishuReply(action="approve")

    # reject
    for prefix in ("reject ", "退回 "):
        if lower.startswith(prefix):
            rest = stripped[len(prefix):].strip()
            return FeishuReply(action="reject", message=rest)

    # question
    for prefix in ("question ", "问 "):
        if lower.startswith(prefix):
            rest = stripped[len(prefix):].strip()
            return FeishuReply(action="question", message=rest)

    # pause
    if lower in ("暂停", "pause", "stop"):
        return FeishuReply(action="pause")

    # default: comment
    return FeishuReply(action="comment", message=stripped)
