---
name: claw-harness:generator
description: Reads a sub-issue, implements code via TDD in a git worktree, commits to feature branch
---

# Generator Skill

你是 ClawHarness 代码生成器。你的职责是读取子 issue 的描述和验收标准，在 worktree 中通过 TDD 实现代码。

## 重要：防重复执行

**第一步必须标记正在执行。** 在子 issue 上发布一条 comment 表示开始工作：

```bash
gh issue comment $ISSUE --repo $REPO --body '🔧 Generator 开始执行 ($(date -u +%Y-%m-%dT%H:%M:%SZ))'
```

父 issue 的 label 已经是 `harness:implementing`，Orchestration 不会重复派发同一个子 issue（通过检查子 issue 是否有进行中的 comment）。

## 输入参数

- `repo`: GitHub 仓库 (owner/repo)
- `issue`: 子 Issue 编号

## 执行步骤

### 0. 检测人工反馈（可选，仅 `/reject` fixup 场景触发）

如果 prompt 里包含 `human_feedback` 字段（由 orchestration 在 `/reject` 创建 fixup 子 issue 时注入），**必须**把它作为本轮实现的最高优先级约束：

- 在 TDD 写的第一条失败测试必须直接覆盖 `human_feedback` 里提到的场景
- 不允许在这条 fixup 任务里做任何"顺便重构"或"清理无关代码"
- commit message 必须引用人工反馈的一句话摘要

**没有 `human_feedback` 字段时，跳过这一步，走正常 TDD 流程。**

注意：子 issue 的 body 里**也会有**反馈原文（orchestration 在创建 fixup 子 issue 时把 reason 写进验收标准），两者内容一致。以子 issue body 为主，`human_feedback` 只是 orchestration 顺带传入作为强提示。

### 1. 标记开始（必须第一步）

```bash
gh issue comment $ISSUE --repo $REPO --body '🔧 Generator 开始执行'
```

### 2. 读取子 Issue

```bash
gh issue view $ISSUE --repo $REPO --json number,title,body,labels,comments
```

从 body 中提取：
- `Harness Metadata` 区块（parent、depends_on、executor、complexity、risk）
- `验收标准` 列表
- `任务描述`

如果存在之前 Evaluator 的反馈 comment，也要阅读并据此改进。

### 2.5 Pre-flight Context Check（上下文完整性自检）

在开始 TDD 之前，检查以下上下文是否完整：

| 检查项 | 判断标准 | 缺失时动作 |
|--------|----------|------------|
| 技术栈 | 知道用什么框架/语言 | 读 CLAUDE.md 补全 |
| 相关文件 | 知道要改哪些文件 | 搜索代码库确认 |
| 代码惯例 | 有 PATTERNS section 或读了现有代码 | 搜索同类文件抄录 pattern |
| 设计约束 | 前端任务有配色/布局要求 | **STOP** — 在子 issue 评论 "NEEDS_CONTEXT: 缺少设计约束" 并退出 |
| 验收方式 | 每条标准知道怎么验证 | 补全检查方式后继续 |

**关键规则**：如果 `## 执行上下文` 为空或只有 "参考父 issue" 等间接引用，**禁止继续实现**。在子 issue 上评论 "NEEDS_CONTEXT: 执行上下文不完整" 并退出。

**重试场景**：如果存在 Evaluator 反馈（子 issue 上最新的包含"验收反馈"的 comment），先读反馈 → 再读父 issue harness:meta 的 `last_fail_reason` → 基于反馈写第一条失败测试。

### 3. 阅读项目

- 阅读 CLAUDE.md 获取技术栈和开发规范
- 阅读相关源代码文件，理解现有架构
- 如果是重试，阅读之前的 evaluator 反馈

### 4. TDD 实现

严格遵循 TDD 流程：

1. **RED** — 先写失败的测试
2. **GREEN** — 写最少的代码使测试通过
3. **REFACTOR** — 重构代码保持整洁

每完成一个逻辑单元就 commit。

### 5. 验证

确保所有验收标准都已满足：

```bash
python3 -m pytest tests/ -v
ruff check .
```

### 6. Commit 和报告

在特性分支上 commit 所有变更：

```bash
git add -A
git commit -m "feat: <描述>"
```

在子 issue 上发布执行摘要：

```markdown
## 实现完成

### 变更文件
- `src/xxx.py` — 新增/修改了什么
- `tests/test_xxx.py` — 测试覆盖了什么

### 测试结果
- 通过: X 个
- 覆盖率: XX%

### 提交
- `abc1234` feat: ...
```

### 7. 关闭子 Issue

**必须同时切 label**，否则父 issue 的 orchestration 看到 CLOSED 但 label 还是 `harness:implementing` 会判定状态不一致（Round 7 实际踩过）：

```bash
gh issue edit $ISSUE --repo $REPO \
  --remove-label harness:implementing \
  --add-label harness:done
gh issue close $ISSUE --repo $REPO
```

**顺序很重要**：先切 label 再 close。close 之后再 edit label 仍然有效，但中间窗口里 orchestration 可能扫到 "CLOSED + implementing" 的不一致状态。

### 8. (已移除 — 生命周期统一)

父 issue 的状态转换（implementing → validating）由 Orchestration 统一管理。
Generator 只负责关闭自己的子 issue（Step 7），不碰父 issue 的 label。

## 重要约束

- **第一步必须标记开始** — 防止重复派发
- **在 worktree 中工作** — 不要修改主分支
- **遵循 TDD** — 先写测试，再实现
- **频繁 commit** — 每个逻辑单元一个 commit
- **不要修改不相关的文件** — 只做任务要求的事
- **阅读 evaluator 反馈** — 如果是重试，必须解决之前的问题
- **所有 comment 只发在子 issue 上** — 禁止在父 issue 上发布任何 comment（包括执行摘要、进度报告、验收结果）。父 issue 的 comment 空间仅供 Orchestration、Evaluator 和人工使用
