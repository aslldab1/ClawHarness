---
name: claw-harness:orchestration
description: Reads GitHub Issues with harness:* labels, performs state reconciliation, and outputs dispatch-queue.json
---

# Orchestration Skill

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

### 3. 状态修复

对每个 issue 检查 label 与实际产物是否一致：

| 观察到的 Label | 预期产物 | 产物存在 + 超过 30 分钟 | 产物不存在 + 超过 30 分钟 |
|---|---|---|---|
| `harness:planning` | Plan comment | 修复 label → `implementing` 或 `plan-review` | 重新派发 planner |
| `harness:implementing` | 子 issue 关闭 / commit | 推进到下一个子 issue 或 → `validating` | 重新派发 generator |
| `harness:validating` | Evaluator 报告 | 根据报告结果切换 | 重新派发 evaluator |

**关键规则 — 避免错误回退**:
- 当 `harness:validating` 且 evaluator 曾失败（`evaluator_result: fail`），检查 `last_generator_at` 时间戳
- 如果 `last_generator_at` **晚于**评估失败时间，说明 generator 已重新修复代码 → 直接派发 **evaluator**，**不要**回退到 `implementing`
- 只有当没有更新的 generator 运行记录时，才回退到 `implementing` 重新派发 generator
- 当 `evaluator_result: pending`，说明正在等待评估 → 直接派发 evaluator，不做回退

修复时使用 `gh issue edit` 调整 label。

### 4. 决策表

| Label | 动作 | 派发 Skill | 模型 |
|---|---|---|---|
| `harness:new` | 见下方规则 | planner 或 generator | opus / sonnet |
| `harness:planning` | 跳过（进行中） | — | — |
| `harness:plan-review` | 跳过（等待人工） | — | — |
| `harness:implementing` | 查找下一个可执行子 issue | planner 或 generator | opus / sonnet |
| `harness:validating` | 验收 | evaluator | sonnet |
| `harness:human-review` | 跳过 | — | — |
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
