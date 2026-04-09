# Human-Review Slash Commands Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 让 `harness:human-review` 状态可以被人工通过 `/approve` / `/reject` / `/replan` 评论自动推进，不需要手动管理子 issue / 分支 / worktree / 服务。

**Architecture:** 在 `engine/human_review.py` 加纯 Python 解析器（可 pytest 测），输出 `ReviewDecision` 结构体；`skills/orchestration/SKILL.md` 新增 §3.5 section 调用这个 CLI 然后按结果 apply gh 命令；`scripts/patrol.sh` 把 parent issue 的 `human_feedback` 作为 prompt 字段注入 planner/generator。LLM 只读结构化决策，不碰判定。

**Tech Stack:** Python 3.11+, pytest, `gh` CLI, dataclasses, 现有的 `engine/github_client.py` 基础设施

**Spec:** [`docs/superpowers/specs/2026-04-09-human-review-slash-commands-design.md`](../specs/2026-04-09-human-review-slash-commands-design.md)

---

## 背景摘要

参考 spec 的"§决策记录"九条结论。实现时需要把握的几个反直觉点：

1. **`/reject` 不 reopen 旧子 issue**，而是**新建** fixup 子 issue，body 里的验收标准 = 人工反馈原文
2. **`reject_streak >= 2` 时下一次 `/reject` 自动升级为 `/replan`**，按 parent issue 计数
3. **slash 解析完全在 Python 里**，skill 只负责 apply 已决策的 gh 命令
4. **"已识别有效命令但执行失败" 必须 ack**（避免死循环）；**无效 slash / 非 slash 不 ack**（允许人工改正重发）
5. 现有 `HarnessMeta` 是 **JSON 格式**（`<!-- harness:meta {"k": "v"} -->`），本次新字段也进 JSON，不引入新格式

## 文件结构（改动全览）

| 文件 | 动作 | 职责 |
|---|---|---|
| `engine/github_client.py` | 修改 | 扩展 `HarnessMeta` 加 5 个 review 相关字段 |
| `engine/human_review.py` | **新建** | `ReviewDecision` 数据结构 + `parse_review_comments()` 核心解析 + CLI 入口 |
| `tests/test_github_client.py` | 修改 | 新增 `HarnessMeta` 新字段的测试 |
| `tests/test_human_review.py` | **新建** | `parse_review_comments()` 的全部边界场景单测 |
| `skills/orchestration/SKILL.md` | 修改 | 决策表改 1 行 + 新增 §3.5 section，展示 `/approve` `/reject` `/replan` 三条 bash 模板 |
| `scripts/patrol.sh` | 修改 | dispatch planner / generator 时把 queue entry 里的 `human_feedback` 作为 prompt 字段注入 |
| `skills/planner/SKILL.md` | 修改 | 新增第 0 步"检测 human_feedback" |
| `skills/generator/SKILL.md` | 修改 | 新增第 0 步"检测 human_feedback" |
| `docs/preflight-audit.html` | 修改 | S5 任务从 pending 改为 done |

---

## Task 1: 扩展 HarnessMeta 支持 review 字段

**Files:**
- Modify: `engine/github_client.py:15-79`
- Test: `tests/test_github_client.py` (新增一个 `TestHarnessMetaReviewFields` 类)

- [ ] **Step 1.1: 写失败的测试 — parse 能读 review 字段**

在 `tests/test_github_client.py` 末尾追加：

```python
class TestHarnessMetaReviewFields:
    def test_parse_review_fields(self):
        text = (
            "<!-- harness:meta "
            '{"last_acked_comment_id": 12345, '
            '"reject_streak": 1, '
            '"human_feedback": "前端起不来", '
            '"action_taken": "reject", '
            '"auto_escalated": false} '
            "-->"
        )
        meta = HarnessMeta.parse(text)
        assert meta is not None
        assert meta.last_acked_comment_id == 12345
        assert meta.reject_streak == 1
        assert meta.human_feedback == "前端起不来"
        assert meta.action_taken == "reject"
        assert meta.auto_escalated is False

    def test_parse_review_fields_defaults(self):
        text = "<!-- harness:meta {} -->"
        meta = HarnessMeta.parse(text)
        assert meta is not None
        assert meta.last_acked_comment_id is None
        assert meta.reject_streak == 0
        assert meta.human_feedback is None
        assert meta.action_taken is None
        assert meta.auto_escalated is False

    def test_render_includes_review_fields(self):
        meta = HarnessMeta(
            last_acked_comment_id=999,
            reject_streak=2,
            human_feedback="test",
            action_taken="approve",
            auto_escalated=True,
        )
        rendered = meta.render()
        parsed = HarnessMeta.parse(rendered)
        assert parsed is not None
        assert parsed.last_acked_comment_id == 999
        assert parsed.reject_streak == 2
        assert parsed.human_feedback == "test"
        assert parsed.action_taken == "approve"
        assert parsed.auto_escalated is True
```

- [ ] **Step 1.2: 运行测试确认失败**

Run: `python3 -m pytest tests/test_github_client.py::TestHarnessMetaReviewFields -v`
Expected: 3 tests FAIL with `AttributeError: 'HarnessMeta' object has no attribute 'last_acked_comment_id'`

- [ ] **Step 1.3: 扩展 HarnessMeta 数据类加 5 个新字段**

在 `engine/github_client.py:15-39` 的 `HarnessMeta` 类里，在 `reason` 字段之后、`_PATTERN` 字段之前加：

```python
    # Review-phase fields
    last_acked_comment_id: int | None = None
    reject_streak: int = 0
    human_feedback: str | None = None
    action_taken: str | None = None
    auto_escalated: bool = False
```

- [ ] **Step 1.4: 更新 HarnessMeta.parse 解析新字段**

在 `engine/github_client.py:58-66` 的 `return HarnessMeta(...)` 调用里，`reason=data.get("reason")` 之后追加：

```python
            last_acked_comment_id=(
                int(data["last_acked_comment_id"])
                if data.get("last_acked_comment_id") is not None
                else None
            ),
            reject_streak=int(data.get("reject_streak", 0)),
            human_feedback=data.get("human_feedback"),
            action_taken=data.get("action_taken"),
            auto_escalated=bool(data.get("auto_escalated", False)),
```

- [ ] **Step 1.5: 更新 HarnessMeta.render 序列化新字段**

在 `engine/github_client.py:68-79` 的 `render` 方法里，把 `payload` dict 换成：

```python
    def render(self) -> str:
        """Serialise this meta block as an HTML comment string."""
        payload: dict = {
            "plan_completed_at": self.plan_completed_at,
            "needs_plan_review": self.needs_plan_review,
            "generator_attempts": self.generator_attempts,
            "planner_reattempts": self.planner_reattempts,
            "evaluator_result": self.evaluator_result,
            "last_fail_reason": self.last_fail_reason,
            "reason": self.reason,
            "last_acked_comment_id": self.last_acked_comment_id,
            "reject_streak": self.reject_streak,
            "human_feedback": self.human_feedback,
            "action_taken": self.action_taken,
            "auto_escalated": self.auto_escalated,
        }
        return f"<!-- harness:meta {json.dumps(payload)} -->"
```

- [ ] **Step 1.6: 运行全部测试确认通过**

Run: `python3 -m pytest tests/test_github_client.py -v`
Expected: 原有测试 + 3 个新测试全部 PASS

- [ ] **Step 1.7: 运行 ruff 确认格式干净**

Run: `ruff check engine/github_client.py tests/test_github_client.py`
Expected: `All checks passed!`

- [ ] **Step 1.8: Commit**

```bash
git add engine/github_client.py tests/test_github_client.py
git commit -m "feat(engine): add review-phase fields to HarnessMeta

Add last_acked_comment_id, reject_streak, human_feedback, action_taken,
auto_escalated to support /approve, /reject, /replan slash command flow."
```

---

## Task 2: 创建 engine/human_review.py 的 ReviewDecision 数据结构 + 模块骨架

**Files:**
- Create: `engine/human_review.py`
- Test: `tests/test_human_review.py`

- [ ] **Step 2.1: 写失败的测试 — ReviewDecision 可以构造**

创建 `tests/test_human_review.py`：

```python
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
```

- [ ] **Step 2.2: 运行测试确认失败**

Run: `python3 -m pytest tests/test_human_review.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'engine.human_review'`

- [ ] **Step 2.3: 创建 engine/human_review.py 骨架**

```python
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
```

- [ ] **Step 2.4: 运行测试确认通过**

Run: `python3 -m pytest tests/test_human_review.py -v`
Expected: 3 tests PASS

- [ ] **Step 2.5: Commit**

```bash
git add engine/human_review.py tests/test_human_review.py
git commit -m "feat(engine): scaffold human_review module with ReviewDecision

Empty ReviewDecision dataclass + constants. Core parse_review_comments
logic lands in the next task."
```

---

## Task 3: 实现 parse_review_comments() 核心解析逻辑

**Files:**
- Modify: `engine/human_review.py`
- Modify: `tests/test_human_review.py`

### 3a. 基础识别（正确 slash）

- [ ] **Step 3a.1: 写失败的测试 — 正常识别 /approve**

在 `tests/test_human_review.py` 追加一个新的 class：

```python
from engine.human_review import parse_review_comments


def _comment(id: int, body: str, assoc: str = "OWNER") -> dict:
    """Build a minimal fake gh comment dict."""
    return {
        "id": id,
        "body": body,
        "authorAssociation": assoc,
        "author": {"login": "tester", "is_bot": False},
    }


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
```

- [ ] **Step 3a.2: 运行测试确认失败**

Run: `python3 -m pytest tests/test_human_review.py::TestParseBasic -v`
Expected: FAIL — `ImportError: cannot import name 'parse_review_comments'`

- [ ] **Step 3a.3: 实现 parse_review_comments 的第一版**

在 `engine/human_review.py` 末尾追加：

```python
def parse_review_comments(
    comments: list[dict],
    *,
    last_acked_id: int,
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
        if comment_id <= last_acked_id:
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
```

- [ ] **Step 3a.4: 运行测试确认通过**

Run: `python3 -m pytest tests/test_human_review.py::TestParseBasic -v`
Expected: 4 tests PASS

- [ ] **Step 3a.5: Commit**

```bash
git add engine/human_review.py tests/test_human_review.py
git commit -m "feat(engine): implement parse_review_comments basic recognition

Supports /approve, /reject, /replan with reason extraction. Next tasks
cover last_acked filtering, escalation, typo handling, and bot filtering."
```

### 3b. 幂等过滤（last_acked_id）

- [ ] **Step 3b.1: 写失败的测试 — 过滤已 ack 评论**

在 `tests/test_human_review.py` 追加：

```python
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
```

- [ ] **Step 3b.2: 运行测试确认通过（上一步已实现此逻辑）**

Run: `python3 -m pytest tests/test_human_review.py::TestParseIdempotence -v`
Expected: 3 tests PASS（因为 Task 3a.3 的实现里 `if comment_id <= last_acked_id: continue` 已经做了）

> 如果 FAIL：说明 Task 3a.3 的实现有 bug，修到 PASS 为止。

- [ ] **Step 3b.3: Commit**

```bash
git add tests/test_human_review.py
git commit -m "test(human_review): cover last_acked_id idempotence filtering"
```

### 3c. Collaborator 过滤 + bot 过滤

- [ ] **Step 3c.1: 写失败的测试 — 非 collaborator / bot 被跳过**

追加：

```python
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
```

- [ ] **Step 3c.2: 运行测试确认通过**

Run: `python3 -m pytest tests/test_human_review.py::TestParseAuthorFilter -v`
Expected: 3 tests PASS

- [ ] **Step 3c.3: Commit**

```bash
git add tests/test_human_review.py
git commit -m "test(human_review): cover collaborator and bot filtering"
```

### 3d. 打错字 / 非 slash 跳过

- [ ] **Step 3d.1: 写失败的测试 — 无效 slash / 非 slash 跳过**

追加：

```python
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
```

- [ ] **Step 3d.2: 运行测试确认通过**

Run: `python3 -m pytest tests/test_human_review.py::TestParseInvalidSlash -v`
Expected: 5 tests PASS

- [ ] **Step 3d.3: Commit**

```bash
git add tests/test_human_review.py
git commit -m "test(human_review): cover typo, non-slash, and edge cases for first-line detection"
```

### 3e. Reason 截断

- [ ] **Step 3e.1: 写失败的测试 — 超长 reason 被截断**

追加：

```python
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
```

- [ ] **Step 3e.2: 运行测试确认通过**

Run: `python3 -m pytest tests/test_human_review.py::TestParseReasonTruncation -v`
Expected: 4 tests PASS

- [ ] **Step 3e.3: Commit**

```bash
git add tests/test_human_review.py
git commit -m "test(human_review): cover reason truncation at 2000 chars"
```

### 3f. reject_streak 升级

- [ ] **Step 3f.1: 写失败的测试 — reject_streak >= 2 自动升级**

追加：

```python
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
```

- [ ] **Step 3f.2: 运行测试确认通过**

Run: `python3 -m pytest tests/test_human_review.py::TestParseRejectStreakEscalation -v`
Expected: 5 tests PASS

- [ ] **Step 3f.3: 检查覆盖率**

Run: `python3 -m pytest tests/test_human_review.py --cov=engine.human_review --cov-report=term-missing`
Expected: `engine/human_review.py` 覆盖率 >= 90%。未覆盖的行应该只有 CLI 入口（下个 task 实现）。

- [ ] **Step 3f.4: Commit**

```bash
git add tests/test_human_review.py
git commit -m "test(human_review): cover reject_streak escalation to /replan"
```

---

## Task 4: 加 CLI 入口，让 orchestration skill 能 subprocess 调用

**Files:**
- Modify: `engine/human_review.py`
- Modify: `tests/test_human_review.py`

- [ ] **Step 4.1: 写失败的测试 — CLI 打印 JSON 到 stdout**

在 `tests/test_human_review.py` 追加：

```python
import subprocess
import sys
from unittest.mock import patch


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
```

Don't forget to add `import json` at the top if not already there.

- [ ] **Step 4.2: 运行测试确认失败**

Run: `python3 -m pytest tests/test_human_review.py::TestCLI -v`
Expected: FAIL — `No module named engine.human_review.__main__` 或类似

- [ ] **Step 4.3: 实现 CLI main()**

在 `engine/human_review.py` 末尾追加：

```python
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
    decision = parse_review_comments(
        comments=payload.get("comments", []),
        last_acked_id=int(payload.get("last_acked_id", 0)),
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
```

- [ ] **Step 4.4: 运行测试确认通过**

Run: `python3 -m pytest tests/test_human_review.py::TestCLI -v`
Expected: 2 tests PASS

- [ ] **Step 4.5: 全量运行确认没 regression**

Run: `python3 -m pytest tests/ -v`
Expected: 所有测试 PASS（原有 + 本 task 新增的）

- [ ] **Step 4.6: ruff 检查**

Run: `ruff check engine/ tests/`
Expected: `All checks passed!`

- [ ] **Step 4.7: Commit**

```bash
git add engine/human_review.py tests/test_human_review.py
git commit -m "feat(engine): add CLI entry for human_review parser

'python3 -m engine.human_review parse' reads gh-formatted comments +
last_acked_id + reject_streak from stdin JSON, prints ReviewDecision JSON
to stdout. This is how the orchestration skill invokes the parser."
```

---

## Task 5: 更新 orchestration SKILL.md — 决策表 + §3.5 人工评论解析

**Files:**
- Modify: `skills/orchestration/SKILL.md:77` (决策表这一行)
- Modify: `skills/orchestration/SKILL.md` (在 §3 之后插入 §3.5 section)

- [ ] **Step 5.1: 改决策表第 77 行**

用 Edit 工具把：

```
| `harness:human-review` | 跳过 | — | — |
```

改成：

```
| `harness:human-review` | 见 §3.5 评论解析 | approve/reject/replan 直接执行 或 planner/generator | opus / sonnet |
```

- [ ] **Step 5.2: 在 §3 "状态修复" 之后、§4 "决策表" 之前插入 §3.5 新 section**

找到 `### 4. 决策表` 这一行，在它**上面**插入以下完整内容：

```markdown
### 3.5 Human-Review 评论解析

对每个 `harness:human-review` 的父 issue，执行以下流程来决定推进方向：

#### 3.5.1 调用 Python 解析器

```bash
# 读取当前 meta（获取 last_acked_comment_id 和 reject_streak）
META_JSON=$(gh api repos/$REPO/issues/$ISSUE/comments \
  --jq '[.[] | select(.body | contains("harness:meta"))] | last.body // empty' \
  | python3 -c "
import sys, re, json
text = sys.stdin.read()
m = re.search(r'<!--\s*harness:meta\s+(\{.*?\})\s*-->', text, re.DOTALL)
print(m.group(1) if m else '{}')
")
LAST_ACKED=$(echo "$META_JSON" | python3 -c "import sys,json;print(json.load(sys.stdin).get('last_acked_comment_id') or 0)")
REJECT_STREAK=$(echo "$META_JSON" | python3 -c "import sys,json;print(json.load(sys.stdin).get('reject_streak') or 0)")

# 拉所有 comments（带 authorAssociation 和 author.type）
COMMENTS_JSON=$(gh api repos/$REPO/issues/$ISSUE/comments \
  --jq '[.[] | {id, body, authorAssociation: .author_association, author: {login: .user.login, is_bot: (.user.type == "Bot")}}]')

# 构造 stdin payload 并调 parser
PAYLOAD=$(jq -n \
  --argjson comments "$COMMENTS_JSON" \
  --argjson last_acked_id "$LAST_ACKED" \
  --argjson reject_streak "$REJECT_STREAK" \
  '{comments: $comments, last_acked_id: $last_acked_id, reject_streak: $reject_streak}')

DECISION=$(echo "$PAYLOAD" | python3 -m engine.human_review parse)

COMMAND=$(echo "$DECISION" | python3 -c "import sys,json;print(json.load(sys.stdin).get('command') or '')")
REASON=$(echo "$DECISION" | python3 -c "import sys,json;print(json.load(sys.stdin).get('reason') or '')")
ACK_ID=$(echo "$DECISION" | python3 -c "import sys,json;print(json.load(sys.stdin).get('ack_comment_id') or 0)")
NEW_STREAK=$(echo "$DECISION" | python3 -c "import sys,json;print(json.load(sys.stdin).get('new_reject_streak') or 0)")
ESCALATED=$(echo "$DECISION" | python3 -c "import sys,json;print('true' if json.load(sys.stdin).get('auto_escalated') else 'false')")
```

#### 3.5.2 根据 command 分支执行

**如果 `COMMAND == ""`**：跳过此 issue（没有新评论信号）。

**如果 `COMMAND == "/approve"`**：

```bash
# 1. Merge Draft PR (squash + auto delete remote branch)
PR=$(gh pr list --repo $REPO --head harness/issue-$ISSUE --state open --json number --jq '.[0].number // empty')
if [[ -n "$PR" ]]; then
  gh pr ready $PR --repo $REPO
  gh pr merge $PR --repo $REPO --squash --delete-branch || {
    # merge 失败：仍然 ack，切回 validating，让人工介入
    ACTION_TAKEN="approve_failed"
    gh issue comment $ISSUE --repo $REPO --body "⚠️ /approve 处理失败: gh pr merge 报错，请人工 merge 后重新 /approve"
    # 写 meta 并 return（不 done）
    # ... (参见 §3.5.3 写 meta)
  }
else
  # 没有 PR：切回 validating 让 evaluator 重跑 push
  ACTION_TAKEN="approve_blocked_no_pr"
  gh issue edit $ISSUE --repo $REPO --remove-label harness:human-review --add-label harness:validating
  # 写 meta 并 return
fi

# 2. 清理 worktree / 本地分支 / 服务
WT="$WORK_DIR/worktrees/issue-$ISSUE"
if [[ -f "$WORK_DIR/services/issue-$ISSUE.pid" ]]; then
  PID=$(awk '{print $1}' "$WORK_DIR/services/issue-$ISSUE.pid")
  kill -TERM -- -$PID 2>/dev/null || kill -TERM $PID 2>/dev/null || true
  rm -f "$WORK_DIR/services/issue-$ISSUE.pid"
fi
git -C "$PROJECT_DIR" worktree remove "$WT" --force 2>/dev/null || true
git -C "$PROJECT_DIR" branch -D harness/issue-$ISSUE 2>/dev/null || true

# 3. 关闭所有子 issue
gh issue list --repo $REPO --search "parent: #$ISSUE in:body" --state open --json number --jq '.[].number' \
  | xargs -I{} gh issue close {} --repo $REPO --comment "父 issue #$ISSUE 已 /approve，子任务一并关闭"

# 4. 父 issue → done + 关闭
gh issue edit $ISSUE --repo $REPO --remove-label harness:human-review --add-label harness:done
gh issue close $ISSUE --repo $REPO

ACTION_TAKEN="approve"
```

**如果 `COMMAND == "/reject"`**（此时 `NEW_STREAK` 已经是 +1 后的值，由 parser 保证）：

```bash
# 1. 新建 fixup 子 issue
CLOSED_CHILDREN=$(gh issue list --repo $REPO --search "parent: #$ISSUE in:body" --state closed --json number --jq '[.[].number] | join(", ")')
DEPENDS_ON=${CLOSED_CHILDREN:-"(none)"}
TITLE_SUFFIX=$(echo "$REASON" | head -1 | cut -c1-60)

gh issue create --repo $REPO \
  --title "修复: $TITLE_SUFFIX" \
  --label "harness:new" \
  --body "- parent: #$ISSUE
- depends_on: $DEPENDS_ON

## 任务描述
人工在 review 阶段反馈的问题，需要针对现有实现做增量修复。
Worktree / 分支 / 前端服务都保留，在现有代码上继续改。

## 验收标准
$REASON
"

# 2. 父 issue 回 implementing（不动 worktree / 分支 / 服务）
gh issue edit $ISSUE --repo $REPO --remove-label harness:human-review --add-label harness:implementing

ACTION_TAKEN="reject"
```

**如果 `COMMAND == "/replan"`**（可能是显式触发，也可能是 auto_escalated）：

```bash
# 1. 关闭 Draft PR
PR=$(gh pr list --repo $REPO --head harness/issue-$ISSUE --state open --json number --jq '.[0].number // empty')
[[ -n "$PR" ]] && gh pr close $PR --repo $REPO --comment "父 issue /replan，此 PR 作废"

# 2. Kill 服务 + 删 worktree + 删分支（本地 + 远端）
WT="$WORK_DIR/worktrees/issue-$ISSUE"
if [[ -f "$WORK_DIR/services/issue-$ISSUE.pid" ]]; then
  PID=$(awk '{print $1}' "$WORK_DIR/services/issue-$ISSUE.pid")
  kill -TERM -- -$PID 2>/dev/null || kill -TERM $PID 2>/dev/null || true
  rm -f "$WORK_DIR/services/issue-$ISSUE.pid"
fi
git -C "$PROJECT_DIR" worktree remove "$WT" --force 2>/dev/null || true
git -C "$PROJECT_DIR" push origin --delete harness/issue-$ISSUE 2>/dev/null || true
git -C "$PROJECT_DIR" branch -D harness/issue-$ISSUE 2>/dev/null || true

# 3. 关闭所有 open 子 issue
gh issue list --repo $REPO --search "parent: #$ISSUE in:body" --state open --json number --jq '.[].number' \
  | xargs -I{} gh issue close {} --repo $REPO --comment "父 issue /replan，此子任务作废等待重新拆分"

# 4. 父 issue 回 planning
gh issue edit $ISSUE --repo $REPO --remove-label harness:human-review --add-label harness:planning

ACTION_TAKEN="replan"
[[ "$ESCALATED" == "true" ]] && ACTION_TAKEN="replan_auto_escalated"
```

#### 3.5.3 写新的 harness:meta comment（所有分支共同步骤）

```bash
# 使用 python 生成 JSON 避免 shell 转义
META_BODY=$(python3 -c "
import json
print(json.dumps({
    'last_acked_comment_id': $ACK_ID,
    'reject_streak': $NEW_STREAK,
    'human_feedback': '''$REASON''',
    'action_taken': '$ACTION_TAKEN',
    'auto_escalated': $ESCALATED,
}, ensure_ascii=False))
")
gh issue comment $ISSUE --repo $REPO --body "<!-- harness:meta $META_BODY -->"
```

#### 3.5.4 写 dispatch-queue.json（reject / replan 才需要）

- `/approve`：不派发任何 skill，直接结束
- `/reject`：追加 `{skill: "orchestration"}` 的 no-op（让下一轮 patrol 的 orchestration 自然派发新建的 fixup 子 issue）—— 实际上什么都不追加，下一轮正常走即可
- `/replan`：追加 planner 条目，把 human_feedback 字段带上：

```json
{
  "repo": "owner/repo",
  "issue": 87,
  "action": "plan",
  "skill": "planner",
  "model": "opus",
  "human_feedback": "前端 streamlit 起不来..."
}
```

#### 3.5.5 失败 / 无效场景

- **无新 slash 评论**：什么都不做（skill 跳过这个 issue）
- **打错字 slash**：parser 已经跳过，下一轮人工改正后会被识别（不 ack）
- **`/approve` 但无 PR**：切回 `harness:validating`，写 `action_taken: approve_blocked_no_pr`，让 evaluator 重跑
- **`/approve` 但 `gh pr merge` 失败**：写 `action_taken: approve_failed`，发失败评论，**仍然 ack**（避免死循环）
```

- [ ] **Step 5.3: 检查 skill 文件没有语法错误**

Run: `python3 -c "print(open('skills/orchestration/SKILL.md').read()[:100])"`
Expected: 前 100 个字符正常打印

- [ ] **Step 5.4: grep 关键字符串验证插入正确**

Run: `grep -n "3.5.1 调用 Python 解析器" skills/orchestration/SKILL.md`
Expected: 应有一行匹配

- [ ] **Step 5.5: Commit**

```bash
git add skills/orchestration/SKILL.md
git commit -m "feat(orchestration): add §3.5 human-review comment parser section

Decision table: harness:human-review no longer 'skip'. Invokes
engine.human_review parser subprocess, then applies /approve, /reject,
/replan bash templates. Writes harness:meta with last_acked_comment_id
and reject_streak for idempotence."
```

---

## Task 6: patrol.sh 把 human_feedback 作为 prompt 字段注入

**Files:**
- Modify: `scripts/patrol.sh:106-171` (Phase 2 dispatch 循环)

- [ ] **Step 6.1: 找到 dispatch 循环**

Run: `grep -n 'jq -c .\[\]. "\$QUEUE"' scripts/patrol.sh`
Expected: 大约在 line 106 找到 `jq -c '.[]' "$QUEUE" | while read -r entry; do`

- [ ] **Step 6.2: 在 entry 字段提取块加 HUMAN_FEEDBACK**

在 `scripts/patrol.sh` 的 dispatch 循环里，`BRANCH=$(echo "$entry" | jq -r '.branch // empty')` 这行之后，`[[ -z "$BRANCH" ]] && BRANCH=...` 之前，插入：

```bash
  HUMAN_FEEDBACK=$(echo "$entry" | jq -r '.human_feedback // empty')
```

- [ ] **Step 6.3: 为 planner case 注入 human_feedback 字段**

找到 planner case 分支（`    planner)` 开始的那段），把 `(cd "$PROJECT_DIR" && claude -p ... "$(strip_frontmatter "$SKILL_FILE")` 里的 prompt 文本改成：

```bash
      PLANNER_PROMPT="$(strip_frontmatter "$SKILL_FILE")

repo: $REPO
issue: $ISSUE"
      [[ -n "$HUMAN_FEEDBACK" ]] && PLANNER_PROMPT="$PLANNER_PROMPT
human_feedback: $HUMAN_FEEDBACK"

      (cd "$PROJECT_DIR" && claude -p --dangerously-skip-permissions "$PLANNER_PROMPT" \
        --model "$MODEL" \
        --verbose --output-format stream-json \
        ) | tee "$LOG" || echo "[patrol] WARNING: planner exited non-zero for #$ISSUE"
```

- [ ] **Step 6.4: 同理 generator case**

把 generator case 的 prompt 改成：

```bash
      GENERATOR_PROMPT="$(strip_frontmatter "$SKILL_FILE")

repo: $REPO
issue: ${CHILD:-$ISSUE}"
      [[ -n "$HUMAN_FEEDBACK" ]] && GENERATOR_PROMPT="$GENERATOR_PROMPT
human_feedback: $HUMAN_FEEDBACK"

      (cd "$WT_DIR" && claude -p --dangerously-skip-permissions "$GENERATOR_PROMPT" \
        --model "$MODEL" \
        --verbose --output-format stream-json \
        ) | tee "$LOG" || echo "[patrol] WARNING: generator exited non-zero for #${CHILD:-$ISSUE}"
```

- [ ] **Step 6.5: 运行 shellcheck（如果已安装）**

Run: `shellcheck scripts/patrol.sh 2>/dev/null || echo "shellcheck not installed, skipping"`
Expected: 无错误，或 shellcheck 不存在（可跳过）

- [ ] **Step 6.6: 快速 sanity —— 用 bash -n 检查语法**

Run: `bash -n scripts/patrol.sh`
Expected: 无输出（语法正确）

- [ ] **Step 6.7: Commit**

```bash
git add scripts/patrol.sh
git commit -m "feat(patrol): inject human_feedback from queue entry into skill prompts

Planner and generator now receive an optional 'human_feedback:' prompt
field when the orchestration decides to carry human review feedback into
the next round."
```

---

## Task 7: planner SKILL.md 加第 0 步处理 human_feedback

**Files:**
- Modify: `skills/planner/SKILL.md` (在 "## 执行步骤" 下，"### 1. 切换 Label" 之前插入 "### 0. 检测人工反馈")

- [ ] **Step 7.1: 读当前 planner skill 结构找插入点**

Run: `grep -n "^### " skills/planner/SKILL.md`
Expected: 看到 `### 1. 切换 Label` 的行号

- [ ] **Step 7.2: 插入 §0 新 section**

在 `### 1. 切换 Label` **上面**插入：

```markdown
### 0. 检测人工反馈（可选，仅 re-plan 场景触发）

如果 prompt 里包含 `human_feedback` 字段（由 orchestration 在 `/replan` 或连续 `/reject` 升级时注入），**必须**把它当作本轮规划的最高优先级约束：

- 在规划第一步把 `human_feedback` 的全文作为"上一轮失败原因"记录
- 新拆分的子任务必须在验收标准里显式体现如何解决这个反馈
- 在 issue 上发布的执行计划里新增一段 "## 上一轮反馈" 引用 feedback 原文
- 如果反馈涉及具体文件 / 模块 / 配置（例如 "PYTHONPATH 没设"、"streamlit 导入失败"），优先生成解决这些问题的子任务

**没有 `human_feedback` 字段时，跳过这一步，走正常规划流程。**

示例：prompt 里出现 `human_feedback: 前端 streamlit 起不来，方案要重做` 时，第一个子任务的标题应该类似 "修复 Python 模块导入路径（PYTHONPATH / conftest.py / pyproject.toml）"。
```

- [ ] **Step 7.3: 验证插入**

Run: `grep -n "### 0. 检测人工反馈" skills/planner/SKILL.md`
Expected: 一行匹配

- [ ] **Step 7.4: Commit**

```bash
git add skills/planner/SKILL.md
git commit -m "feat(planner): add §0 human_feedback detection step

When the prompt carries human_feedback (from /replan or escalated /reject),
planner must treat it as top-priority constraint in the new plan."
```

---

## Task 8: generator SKILL.md 加第 0 步处理 human_feedback

**Files:**
- Modify: `skills/generator/SKILL.md`

- [ ] **Step 8.1: 找到插入点**

Run: `grep -n "^### " skills/generator/SKILL.md`
Expected: 找到 `### 1. 标记开始`

- [ ] **Step 8.2: 在 `### 1. 标记开始` 上方插入 §0**

```markdown
### 0. 检测人工反馈（可选，仅 `/reject` fixup 场景触发）

如果 prompt 里包含 `human_feedback` 字段（由 orchestration 在 `/reject` 创建 fixup 子 issue 时注入），**必须**把它作为本轮实现的最高优先级约束：

- 在 TDD 写的第一条失败测试必须直接覆盖 `human_feedback` 里提到的场景
- 不允许在这条 fixup 任务里做任何"顺便重构"或"清理无关代码"
- commit message 必须引用人工反馈的一句话摘要

**没有 `human_feedback` 字段时，跳过这一步，走正常 TDD 流程。**

注意：子 issue 的 body 里**也会有**反馈原文（orchestration 在创建 fixup 子 issue 时把 reason 写进验收标准），两者内容一致。以子 issue body 为主，`human_feedback` 只是 orchestration 顺带传入作为强提示。
```

- [ ] **Step 8.3: 验证**

Run: `grep -n "### 0. 检测人工反馈" skills/generator/SKILL.md`
Expected: 一行匹配

- [ ] **Step 8.4: Commit**

```bash
git add skills/generator/SKILL.md
git commit -m "feat(generator): add §0 human_feedback detection step

When the prompt carries human_feedback (from /reject fixup dispatch),
generator must treat it as top-priority constraint for its first test."
```

---

## Task 9: 更新 preflight-audit.html 标记 S5 完成

**Files:**
- Modify: `docs/preflight-audit.html`

- [ ] **Step 9.1: 找 S5 当前状态**

Run: `grep -n "S5" docs/preflight-audit.html | head -20`
Expected: 看到 S5 的一行或几行，记录其当前 class / 文本

- [ ] **Step 9.2: 把 S5 从 pending/in-progress 改成 done**

用 Edit 工具把 S5 那一行（假设是 `<tr class="pending"><td>S5</td>...`）改成 `<tr class="done">...`，同时把状态单元格的文字从 `未开始` / `进行中` 改为 `已完成 (2026-04-09)`。

**具体改动取决于该文件的实际结构**，用 Read 工具读一下 S5 附近的 10 行，再用 Edit 工具做一个 old_string/new_string 替换。

- [ ] **Step 9.3: 用 Read 确认改动生效**

Read 该文件 S5 那几行，确认状态已变成 done。

- [ ] **Step 9.4: Commit**

```bash
git add docs/preflight-audit.html
git commit -m "docs: mark S5 (human-review auto-transition) as done"
```

---

## 最终验收

- [ ] **全量测试**

Run: `python3 -m pytest tests/ -v`
Expected: 全部 PASS，总数 = (原 109) + 25 左右（本次新增）

- [ ] **覆盖率检查**

Run: `python3 -m pytest tests/test_human_review.py --cov=engine.human_review --cov-report=term-missing`
Expected: `engine/human_review.py` 覆盖率 >= 90%

- [ ] **Ruff 全局检查**

Run: `ruff check engine/ tests/`
Expected: `All checks passed!`

- [ ] **CLI smoke test**

Run:
```bash
echo '{"comments":[{"id":1,"body":"/approve ok","authorAssociation":"OWNER","author":{"login":"me","is_bot":false}}],"last_acked_id":0,"reject_streak":0}' \
  | python3 -m engine.human_review parse
```
Expected stdout:
```json
{"command": "/approve", "reason": "ok", "ack_comment_id": 1, "new_reject_streak": 0, "auto_escalated": false}
```

- [ ] **patrol.sh 语法检查**

Run: `bash -n scripts/patrol.sh`
Expected: 无输出

- [ ] **Git log 确认 9 个 task 的 commit 都在**

Run: `git log --oneline -20`
Expected: 能看到 Task 1-9 各自的 commit message

---

## 验证：真实 E2E 演练（可选，需要一个 harness:human-review 的 issue）

**不在本计划强制范围**。实现完成后，可在下一个走到 `human-review` 的 issue 上手动试一轮：

1. 在 parent issue 评论 `/approve ok`，等 patrol 下一轮 → 断言 PR merged + issue closed + worktree removed
2. 另一个 issue 试 `/reject 按钮没对齐` → 断言新建了 fixup 子 issue + 父 issue 切 implementing
3. 另一个 issue 试 `/replan 方案重做` → 断言 PR closed + worktree/branch 清空 + 父 issue 切 planning

---

## 风险点小结（实现时注意）

1. **`HarnessMeta` 原生 JSON 格式 vs 现有 skill 写的 YAML-ish 格式不一致** —— 本次新 meta 字段全部走 JSON，和现有 `engine/github_client.py` 的 parser 一致。**不触碰现有 YAML-ish 的 meta comments**（evaluator / planner 原有流程）。
2. **`/approve` merge 是不可逆动作** —— 所有失败路径都必须 ack 才能跳出死循环，失败信息发评论通知人工
3. **Bot 过滤** —— GitHub `author.type` 字段是 `"Bot"` 字符串，parser 里用 `is_bot` 布尔字段，skill 侧的 jq 转换（`.user.type == "Bot"`）必须和 parser 的期望对齐（已在 §3.5.1 的 jq 表达式里处理）
4. **jq 拼接 payload** —— 大量 bash 嵌套转义，调试时先手动跑 `echo "$PAYLOAD" | jq .` 确认 shape 正确再发给 python
5. **`reject_streak` 的重置语义** —— `/approve` 和 `/replan` 都重置为 0，只有 `/reject` 自增
