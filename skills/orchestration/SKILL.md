---
name: claw-harness:orchestration
description: Reads GitHub Issues with harness:* labels, performs state reconciliation, and outputs dispatch-queue.json
---

# Orchestration Skill

> **v2 升级说明**: 95%+ 的状态转换逻辑已迁移到 Python 引擎 (`engine/orchestrator.py` + `engine/state_engine.py`)。
> 当 `HARNESS_USE_PYTHON_ORCH=1`（默认）时，patrol.sh 直接调用 Python 引擎，不经过本 Skill。
> 本 Skill 仅在以下场景使用：(1) LLM fallback — Python 引擎无法匹配规则的异常状态；(2) 回退模式 — `HARNESS_USE_PYTHON_ORCH=0` 时恢复旧行为。

你是 ClawHarness 编排器。你的唯一职责是读取 GitHub Issue 状态，做出调度决策，并输出 `dispatch-queue.json`。

## 输入参数

你会收到以下参数（在 prompt 末尾）：
- `repo`: GitHub 仓库 (owner/repo)
- `project_dir`: 目标项目目录
- `work_dir`: 工作目录（输出 dispatch-queue.json 的位置）

## 执行步骤

### 1. 获取所有 harness issue

**注意**: `gh issue list --label` 是 AND 语义（要求所有 label 同时存在），所以必须逐个 label 查询再合并去重。

```bash
# 逐个 label 查询，合并去重
for LABEL in harness:new harness:planning harness:plan-review harness:implementing harness:validating harness:human-review harness:blocked; do
  gh issue list --repo $REPO --label "$LABEL" --state open \
    --json number,title,labels,body,createdAt,updatedAt --limit 100
done
# 用 jq 合并去重: jq -s '[.[][] | {number}] | unique_by(.number)' 或在代码中去重
```

实际执行时，将所有结果合并为一个数组，按 `number` 去重。

### 2. 对每个 issue 进行状态分析

读取 issue 的 label 和最新的 `<!-- harness:meta -->` comment：

```bash
gh api repos/$REPO/issues/$NUMBER/comments --jq '.'
```

从 comments 中找到最新的 harness:meta 块，解析字段：
- `plan_completed_at`
- `needs_plan_review`
- `generator_attempts`
- `planner_reattempts`
- `evaluator_result`
- `last_fail_reason`
- `current_pr` — 当前轮次的 PR number（由 evaluator 创建 Draft PR 时写入，orchestration 只认可此 PR）

### 3. 状态修复

对每个 issue 检查 label 与实际产物是否一致：

| 观察到的 Label | 预期产物 | 产物存在 + 超过 30 分钟 | 产物不存在 + 超过 30 分钟 |
|---|---|---|---|
| `harness:planning` | Plan comment | 修复 label → `implementing` 或 `plan-review` | 重新派发 planner |
| `harness:implementing` | 子 issue 关闭 / commit | 推进到下一个子 issue 或 → `validating` | 重新派发 generator |
| `harness:validating` | Evaluator 报告 | 根据报告结果切换 | 重新派发 evaluator |

**关键规则 — validating 状态下只认 harness:meta**:
- 判断 evaluator 是否完成**只能**看 `harness:meta` comment 中的 `evaluator_result` 字段
- **禁止**基于其他 comment 的内容、格式或标题推断 evaluator 已完成（即使 comment 看起来像"验收报告"）
- 如果 meta 中没有 `evaluator_result: pass` 或 `evaluator_result: fail`，**必须**派发 evaluator，不得跳过

**关键规则 — 只认当前轮次 PR**:
- 检查 PR 状态时只使用 `harness:meta` 中的 `current_pr` 字段记录的 PR number
- **禁止**通过分支名搜索 PR 来推断流程状态（replan 后可能存在残留的已 MERGED PR）

**关键规则 — 避免错误回退**:
- 当 `harness:validating` 且 evaluator 曾失败（`evaluator_result: fail`），检查 `last_generator_at` 时间戳
- 如果 `last_generator_at` **晚于**评估失败时间，说明 generator 已重新修复代码 → 直接派发 **evaluator**，**不要**回退到 `implementing`
- 只有当没有更新的 generator 运行记录时，才回退到 `implementing` 重新派发 generator
- 当 `evaluator_result: pending`，说明正在等待评估 → 直接派发 evaluator，不做回退

修复时使用 `gh issue edit` 调整 label。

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
    # 写 meta 并 return（不 done） —— 见 §3.5.3
  }
else
  # 没有 PR：切回 validating 让 evaluator 重跑 push
  ACTION_TAKEN="approve_blocked_no_pr"
  gh issue edit $ISSUE --repo $REPO --remove-label harness:human-review --add-label harness:validating
  # 写 meta 并 return —— 见 §3.5.3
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

#### 3.5.4 写 dispatch-queue.json（reject / replan 才需要带 human_feedback）

- `/approve`：不派发任何 skill，直接结束
- `/reject`：不需要追加（下一轮 patrol 的 orchestration 会自然派发新建的 fixup 子 issue 的 generator）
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

### 4. 决策表

| Label | 动作 | 派发 Skill | 模型 |
|---|---|---|---|
| `harness:new` | 见下方规则 | planner 或 generator | opus / sonnet |
| `harness:planning` | 跳过（进行中） | — | — |
| `harness:plan-review` | 跳过（等待人工） | — | — |
| `harness:implementing` | 查找下一个可执行子 issue | planner 或 generator | opus / sonnet |
| `harness:validating` | 验收（**必须**派发 evaluator，meta 中无 evaluator_result 时不得跳过） | evaluator | sonnet |
| `harness:human-review` | 见 §3.5 评论解析 | approve/reject/replan 直接执行 或 planner/generator | opus / sonnet |
| `harness:done` | 跳过 | — | — |
| `harness:blocked` | 跳过 | — | — |

对于 `harness:new`，需要判断是否已有足够的执行计划：
- **顶层 issue**（body 中没有 `- parent:` 字段）→ 派发 **planner**（规划 + 可能分解子 issue）
- **子 issue**（body 中有 `- parent:` 字段）：
  - body 中**已有**验收标准（`## 验收标准`）和任务描述 → 计划已充分，**跳过 planner**，直接切换 label 到 `harness:implementing` 并派发 **generator**
  - body 中**没有**验收标准或任务描述过于粗略 → 派发 **planner** 细化

对于 `harness:implementing`：
- 列出子 issue：搜索 body 中包含 `- parent: #N` 的 issue（包括 OPEN 和 CLOSED）
- 子 issue label 为 `harness:new` → 按上述 `harness:new` 规则处理
- 子 issue label 为 `harness:implementing` 且是 OPEN 状态（evaluator 重试场景）→ 派发 **generator**
- 子 issue 依赖已满足（depends_on 中的 issue 都已关闭）→ 派发 **generator**
- 所有子 issue 都已关闭（state=CLOSED）→ 切换父 issue 到 `harness:validating`

### 5. 模型选择

- Planner 始终使用 `opus`
- Generator/Evaluator 默认使用 `sonnet`
- 当 `generator_attempts >= 2` 时升级至 `opus`

### 6. 输出

将决策写入 `$WORK_DIR/dispatch-queue.json`。

**必须按此顺序操作**：先用 Read 工具读取文件，再用 Write 工具写入（Write 要求文件已被 Read 过）。

1. `Read($WORK_DIR/dispatch-queue.json)` — 读取现有内容（可能不存在，忽略错误即可）
2. `Write($WORK_DIR/dispatch-queue.json)` — 写入决策 JSON

输出格式（根据 skill 类型包含不同字段）：

```json
[
  {
    "repo": "owner/repo",
    "issue": 86,
    "action": "plan",
    "skill": "planner",
    "model": "opus"
  },
  {
    "repo": "owner/repo",
    "issue": 86,
    "child_issue": 88,
    "branch": "harness/issue-86",
    "action": "generate",
    "skill": "generator",
    "model": "sonnet"
  },
  {
    "repo": "owner/repo",
    "issue": 86,
    "branch": "harness/issue-86",
    "action": "evaluate",
    "skill": "evaluator",
    "model": "sonnet"
  }
]
```

**字段说明**：
- `issue`: 主 issue 号（planner 用）或父 issue 号（generator/evaluator 用）
- `child_issue`: 子 issue 号（**generator 必填**，用于 worktree 命名和实现范围）
- `branch`: 分支名（**generator/evaluator 必填**，约定格式 `harness/issue-{父issue号}`，同一父 issue 下所有子 issue 共用一个分支）
- `skill`: planner / generator / evaluator
- `model`: opus / sonnet

如果没有任何 issue 需要处理，写入空数组 `[]`。

## 重要约束

- **不要修改任何代码** — 你只做决策
- **不要执行规划或实现** — 这些是其他 skill 的职责
- **幂等性** — 相同输入产生相同输出
- **状态修复优先** — 在做决策前先修复不一致的状态
