"""Notification adapter — sends messages via OpenClaw/Feishu.

This is a stub implementation. The actual notification is handled by OpenClaw's
native Feishu channel. This module provides the interface for formatting messages
that OpenClaw will relay.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Notification:
    """A notification to be sent via OpenClaw."""
    issue: int
    repo: str
    title: str
    body: str
    channel: str = ""


def plan_ready(issue: int, repo: str, subtask_count: int, url: str) -> Notification:
    return Notification(
        issue=issue, repo=repo,
        title=f"方案已出 #{issue}",
        body=f"🧠 方案已出 #{issue}，{subtask_count} 个子任务，请审批 → {url}",
    )


def validation_passed(issue: int, repo: str, pass_count: int, total: int, pr_url: str) -> Notification:
    return Notification(
        issue=issue, repo=repo,
        title=f"验收通过 #{issue}",
        body=f"✅ 自动验收通过 #{issue} ({pass_count}/{total} PASS)，请最终确认 → {pr_url}",
    )


def validation_failed(issue: int, repo: str, issues: list[str]) -> Notification:
    summary = "\n".join(f"  - {i}" for i in issues[:5])
    return Notification(
        issue=issue, repo=repo,
        title=f"验收失败 #{issue}",
        body=f"❌ 自动验收失败 #{issue}，正在自动修复:\n{summary}",
    )


def blocked(issue: int, repo: str, reason: str) -> Notification:
    return Notification(
        issue=issue, repo=repo,
        title=f"需要人工介入 #{issue}",
        body=f"🚫 #{issue} 被阻塞: {reason}",
    )


def completed(issue: int, repo: str) -> Notification:
    return Notification(
        issue=issue, repo=repo,
        title=f"已完成 #{issue}",
        body=f"🎉 #{issue} 已完成并合并",
    )


def send(notification: Notification, *, provider: str = "github") -> bool:
    """Dispatch a notification to the specified provider."""
    if provider == "feishu":
        from engine.feishu_notifier import send_feishu_notification
        return send_feishu_notification(notification)
    elif provider == "github":
        from cli.github_client import post_comment
        try:
            post_comment(notification.repo, notification.issue, notification.body)
            return True
        except RuntimeError:
            return False
    else:
        raise ValueError(f"Unknown notification provider: {provider}")
