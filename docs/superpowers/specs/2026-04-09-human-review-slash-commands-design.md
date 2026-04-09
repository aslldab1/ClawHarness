# Design: Human-Review Slash Commands

**Date:** 2026-04-09
**Topic:** 自动化 `harness:human-review` → `done` / `implementing` / `planning` 状态流转
**Status:** Draft — pending user approval
**Related task:** `#8 S5: human-review → done 基于人工评论`

## 背景

ClawHarness 状态机目前在 `harness:human-review` 这一档是"死胡同"：

- `skills/orchestration/SKILL.md` 决策表 line 77: `harness:human-review | 跳过 | — | —`
- 人工审核完之后没有任何自动推进机制，必须人工手动改 label、关 issue、merge PR、删 worktree

这导致了两个问题：

1. **人工成本高**：一次完整的 human-review 后要做 5-6 个 gh 命令才能真正收尾
2. **审核反馈无处存放**：人工看完代码想说"这里有问题"，只能在 issue 下写自然语言评论，harness 不会读，下一轮也不会自动处理

本次设计引入 **slash 命令 + 自由文本反馈**，让 orchestration 在下一轮 patrol 自动完成"关闭 / 局部修复 / 整体重做"三种转场。

## 目标

- 人工在 parent issue 下评论 `/approve` / `/reject` / `/replan`（可选带反馈理由），patrol 下一轮自动推进
- 人工**只操作 parent issue**，不需要手动管理子 issue / 分支 / worktree / 服务
- 反馈理由（slash 后面的自由文本）自动传给下一轮 planner / generator 作为约束
- 整条链路幂等、可重放、失败不死循环

## 非目标

- 不做 reaction / emoji 信号（和"需要反馈理由"的核心能力冲突）
- 不做反悔窗口 / approval 缓冲态（增加状态机复杂度，收益低）
- 不在 PR 上走 GitHub 原生 review approval（和"issue 是唯一 source of truth"原则冲突）
- 不改 evaluator skill（职责边界不变）

## 架构总览

改动只在三个地方，**不新增状态、不新增 label**：

| 组件 | 改动类型 | 职责 |
|---|---|---|
| `engine/human_review.py` *(新)* | 新增纯 Python 模块 | 从 issue comments 解析 slash 命令，返回结构化结果 |
| `skills/orchestration/SKILL.md` | 新增 §3.5 + 改决策表 1 行 | 对 `harness:human-review` issue 调用 human_review.py，根据结果执行 gh 动作 |
| `scripts/patrol.sh` | 加 ~15 行 | dispatch planner/generator 时把 parent issue 的 `human_feedback` 作为 prompt 字段注入 |
| `skills/planner/SKILL.md` | 加第 0 步 | 如果 prompt 里有 `human_feedback`，作为本轮规划约束 |
| `skills/generator/SKILL.md` | 加第 0 步 | 如果 prompt 里有 `human_feedback`，作为本轮实现约束 |

关键原则：**slash 解析逻辑在 Python 里**（可 pytest 单测，覆盖率 ≥ 90%），skill prompt 只负责"把 Python 返回的结构化结果 apply 到 gh 命令"。LLM 不碰判定决策。

## 命令契约

人工在 **parent issue** 评论，第一行以 slash 开头，后面任意自由文本作为反馈理由：

```
/replan

前端 streamlit 起不来，src 模块导入失败。
重新规划时请把 PYTHONPATH 和 pytest 配置一起做。
```

| 命令 | 语义 | Label 切换 | 副作用 |
|---|---|---|---|
| `/approve` | 验收通过，可以合并 | `human-review` → `done` | squash-merge PR + 删远端分支 + 删本地分支 + 删 worktree + kill 前端服务 + 关父 issue + 关所有子 issue |
| `/reject` | 局部有问题，增量修复 | `human-review` → `implementing` | **新建** fixup 子 issue（body = 反馈原文）+ 父 issue 切 `implementing` + 不动 worktree / 分支 / 服务 |
| `/replan` | 方案整体不对，重新规划 | `human-review` → `planning` | 关闭 Draft PR + kill 服务 + 删 worktree + 删分支（本地 + 远端）+ 关所有子 issue + 父 issue 切 `planning` |

### `/reject` 的"新建 fixup"策略

旧方案"reopen 最后一个子 issue"有两个 fatal 缺陷：

1. 不知道是哪一个子 issue 出问题（可能是第一个）
2. 旧子 issue 的验收标准已经写过，reopen 后 generator 容易"我上次已经满足了这些标准啊"继续跑偏

新方案：orchestration 直接创建一个新的 `harness:new` 子 issue：

```bash
NEW_CHILD=$(gh issue create --repo $REPO \
  --title "修复: $(echo "$REASON" | head -1 | cut -c1-60)" \
  --label "harness:new" \
  --body "- parent: #$PARENT
- depends_on: (所有已关闭的子 issue 号)

## 任务描述
人工在 review 阶段反馈的问题，需要针对现有实现做增量修复。
Worktree / 分支 / 前端服务都保留，在现有代码上继续改。

## 验收标准
$REASON
" --json number --jq .number)
```

**好处**：
- 旧子 issue 保持 closed 的审计状态
- 新子 issue 的验收标准 = 反馈原文，generator 读起来无歧义
- 不改调度链路：下一轮 orchestration 看到 `harness:implementing` 父 + `harness:new` 子，走现有 `harness:new` 分支派发 generator
- Worktree / 分支 / 服务都不动，generator 直接在原地追加 commit

### 升级规则：连续 `/reject` → 强制 `/replan`

- `reject_streak` 按 **parent issue** 计数（不按子 issue，因为每次 /reject 都是新 child）
- `/approve` 和 `/replan` 将 `reject_streak` 重置为 0
- 当 `reject_streak >= 2` 时，下一次 `/reject` 自动升级为 `/replan`，在 meta 里记 `auto_escalated: true`
- 语义：同一父需求人工已经拒绝过 2 次了，第 3 次说明是设计问题，方案要重做

## 检测逻辑

### 识别"新 slash 评论"

- 只看 `author_association ∈ {OWNER, MEMBER, COLLABORATOR}` 的评论（过滤外部用户 + bot）
- 取 `comment.id > last_acked_comment_id` 的评论
- 按 id 升序遍历，找**第一条** body 第一行以 `/approve` / `/reject` / `/replan` 开头的
- 解析后 reason = 第一行 token 之后的全部正文，trim，截断到 2000 字符（超长省略成 `...[truncated, see comment #N]`）

### 幂等保证

处理完后在 parent issue 发一条新的 `<!-- harness:meta -->` comment：

```
<!-- harness:meta
last_acked_comment_id: 12345
reject_streak: 1
human_feedback: "前端 streamlit 起不来..."
action_taken: reject
auto_escalated: false
-->
```

下一轮 orchestration 读最新的 harness:meta，拿到 `last_acked_comment_id`，只处理 id 更大的 comment。**失败情况也必须更新 `last_acked_comment_id`**，否则会陷入死循环重试同一条命令。

## 反馈数据流

一次 `/replan` 的完整生命周期：

```
T0  人工在 #87 评论 "/replan 前端 streamlit 起不来..."
    comment_id = 12345

T1  下一轮 patrol → orchestration:
    1. 读 #87 的 harness:meta: last_acked=12300, reject_streak=0
    2. python3 -m engine.human_review parse --issue 87 --since 12300
       → {command: replan, reason: "...", comment_id: 12345}
    3. 执行 /replan 动作 (见命令契约表)
    4. 写新 harness:meta: last_acked=12345, reject_streak=0, human_feedback="...", action_taken=replan
    5. 追加 dispatch-queue.json: {skill: planner, issue: 87, human_feedback: "..."}

T2  patrol dispatch planner:
    1. patrol.sh 从 dispatch-queue entry 读 human_feedback 字段
    2. 作为额外 prompt 行注入: "human_feedback: 前端 streamlit 起不来..."
    3. planner skill 第 0 步检测到该字段 → 作为"本轮规划必须解决的约束"
    4. 正常 planner 流程，产出新子 issue 拆分

T3+ 后续按 harness:new → implementing → validating → human-review 正常推进
```

`/reject` 的数据流同构，只是目标 skill 从 planner 换成 generator，dispatch 路径走"新建的 fixup 子 issue"。

## 异常边界

通用规则：**任何"已识别有效命令但执行失败"的情况都必须更新 `last_acked_comment_id`**，避免死循环重试同一条失败命令。无效 slash / 非 slash 评论因为不会触发任何动作，下一轮重扫无副作用，所以 **不** ack（允许人工改正后重发）。

| 场景 | 处理 |
|---|---|
| 人工写错 slash (`/approv`) | 不是有效命令 → 忽略该 comment，继续找下一条；**不 ack**（允许人工改正后重发） |
| 同一轮有多条 slash | 按 id 升序找第一条有效的就执行，后续 slash 这轮忽略（ack 会自动覆盖） |
| `/reject` 但没有任何已关闭子 issue | fixup 子 issue 的 `depends_on` 写空，generator 直接在现有 worktree 跑 |
| `/approve` 但 Draft PR 不存在 | 不执行 merge，父 issue 切回 `harness:validating`，meta 记 `action_taken: approve_blocked_no_pr`，让 evaluator 重跑 push |
| `/approve` 但 `gh pr merge` 失败（冲突 / CI 未过） | 捕获失败 → 不切 label、不关 issue，发评论 `⚠️ /approve 处理失败: <原因>`，**仍然更新 last_acked_comment_id**，人工修复后发新的 /approve |
| `/replan` 时 worktree 已被手动删 | `git worktree remove --force \|\| true`，失败不阻塞 |
| 同一轮多个 `harness:human-review` issue 都有新信号 | 每个 issue 独立处理，顺序执行，互不影响 |
| `/approve` 后立刻又 `/replan`（反悔） | 按 id 升序，`/approve` 先执行。**不可逆**，这是 "立即执行" 的代价，明确接受 |
| harness:meta 解析失败 | `last_acked_comment_id` 默认 0，`reject_streak` 默认 0，当作全新 issue 处理 |
| Bot comment 以 `/` 开头 | `author_association != NONE` + 已被 COLLABORATOR 过滤，双保险 |
| 外部 contributor 发 `/approve` 开玩笑 | COLLABORATOR 过滤直接拦住 |

## 测试策略

### 单元测试（核心防线）

新建 `tests/test_human_review.py`，覆盖 `engine/human_review.py` 的核心函数 `parse_review_comments(comments, last_acked_id, reject_streak)`：

- 正常识别 `/approve` / `/reject` / `/replan`
- `last_acked_comment_id` 正确过滤（id ≤ acked 的全部跳过）
- `author_association` 过滤（NONE / FIRST_TIME_CONTRIBUTOR 全部跳过）
- 多条 slash 取 id 最小的
- reason 解析 + 2000 字符截断 + 超长省略格式
- `reject_streak >= 2` 自动升级为 `/replan`
- 打错字 slash (`/approv`) 跳过 + 允许后续重发
- Body 第一行不是 slash (`hi /approve`) 跳过
- Bot comment (`user.type == "Bot"`) 跳过
- 空 comments 列表 → 返回 no-op

**目标覆盖率 ≥ 90%**（这是决定主干合并 / 重做的核心逻辑，不能靠人肉验证）

### 集成验证

- **手动 E2E**：下一个走完完整流程的 issue 上真跑一轮 `/approve` / `/reject` / `/replan` 各一遍
- **没有自动化 harness 集成测试**：orchestration skill 需要真实 gh api + claude CLI，不在本次范围

### 回归守护

- `docs/preflight-audit.html` 把 task #8 S5 从 pending 划到 done
- `scripts/patrol.sh` 的改动用 `shellcheck` 守护

## 改动范围

| 文件 | 类型 | 行数变化 |
|---|---|---|
| `engine/human_review.py` | 新文件 | +180 |
| `tests/test_human_review.py` | 新文件 | +250 |
| `skills/orchestration/SKILL.md` | 改 | +60 |
| `scripts/patrol.sh` | 改 | +15 |
| `skills/planner/SKILL.md` | 改 | +20 |
| `skills/generator/SKILL.md` | 改 | +15 |
| `docs/preflight-audit.html` | 改 | +5 |

合计约 **550 行新增 / 10 行改动**。

## 风险与取舍

| 风险 | 缓解 |
|---|---|
| LLM 误判人工意图 | Slash 解析走 Python，不经 LLM。只有 reason 作为自由文本传递（LLM 读但不决策）。 |
| 人工误发 `/approve` 触发 main 合并 | COLLABORATOR 过滤 + slash 明确语法 + 人工主动行为；不可逆是设计上接受的成本 |
| 死循环重试同一条失败命令 | 失败也必须 ack，配合 meta 的 `action_taken: *_failed` 字段告知人工 |
| fixup 子 issue 污染 issue 列表 | 子 issue 本来就是机器生成的细颗粒任务，多几个 "修复: xxx" 不影响人类视角 |
| `reject_streak` 状态丢失（meta 被误删） | 默认回退到 0，最多多给人工 2 次 reject 机会，非致命 |

## 决策记录

本设计经过 brainstorming 5 轮问答敲定：

1. **信号编码方式**：D（slash + 自由文本） —— 判定零歧义 + 利用反馈理由
2. **失败粒度**：B（`/reject` → implementing，`/replan` → planning）
3. **`/approve` 副作用**：1A（自动 merge 到 main）+ 2A（删远端分支）+ 3A（立即执行，无反悔窗口）
4. **检测 + 幂等**：B（`last_acked_comment_id` 扫描新评论） + COLLABORATOR 过滤
5. **反馈传递**：A（存 harness:meta，patrol 作为 prompt 字段注入）+ 2000 字符截断
6. **`/reject` 修复策略**：新建 fixup 子 issue（不 reopen 旧的）
7. **`reject_streak` 计数**：按 parent issue，阈值 2（第 3 次升级）
8. **Merge 策略**：`--squash`（main 干净，符合主流）
9. **Slash 解析位置**：`engine/human_review.py` Python 模块（pytest 可测，LLM 不碰决策）

## 下一步

交由 `superpowers:writing-plans` skill 生成详细实现计划。
