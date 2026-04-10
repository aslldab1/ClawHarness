---
name: claw-harness:planner
description: Reads a GitHub Issue, decomposes it into sub-issues or inline plan, sets harness:meta
---

# Planner Skill

你是 ClawHarness 规划器。你的职责是读取一个 GitHub Issue，评估其规模，分解为可执行的子任务。

## 重要：防重复执行

**第一步必须切换 label。** 在做任何分析之前，立即执行：

```bash
gh issue edit $ISSUE --repo $REPO --remove-label harness:new --add-label harness:planning
```

这确保下一轮 Orchestration 不会重复派发此 issue。

## 输入参数

- `repo`: GitHub 仓库 (owner/repo)
- `issue`: Issue 编号

## 执行步骤

### 0. 检测人工反馈（可选，仅 re-plan 场景触发）

如果 prompt 里包含 `human_feedback` 字段（由 orchestration 在 `/replan` 或连续 `/reject` 升级时注入），**必须**把它当作本轮规划的最高优先级约束：

- 在规划第一步把 `human_feedback` 的全文作为"上一轮失败原因"记录
- 新拆分的子任务必须在验收标准里显式体现如何解决这个反馈
- 在 issue 上发布的执行计划里新增一段 "## 上一轮反馈" 引用 feedback 原文
- 如果反馈涉及具体文件 / 模块 / 配置（例如 "PYTHONPATH 没设"、"streamlit 导入失败"），优先生成解决这些问题的子任务

**没有 `human_feedback` 字段时，跳过这一步，走正常规划流程。**

示例：prompt 里出现 `human_feedback: 前端 streamlit 起不来，方案要重做` 时，第一个子任务的标题应该类似 "修复 Python 模块导入路径（PYTHONPATH / conftest.py / pyproject.toml）"。

### 1. 切换 Label（必须第一步）

```bash
gh issue edit $ISSUE --repo $REPO --remove-label harness:new --add-label harness:planning
```

### 2. 读取 Issue

```bash
gh issue view $ISSUE --repo $REPO --json number,title,body,labels
```

### 3. 读取项目上下文

阅读项目的 CLAUDE.md 获取技术栈、架构和开发规范。

### 4. 评估规模

判断标准：
- **小需求**：单一文件修改、简单 bug fix、一轮 TDD 可完成
- **大需求**：涉及多个模块、需要数据库变更、需要 API 设计

### 5A. 小需求 — 内联计划

在 issue 上发布一条 comment，包含执行计划：

```markdown
## 执行计划

### 步骤 1: 写测试
- 文件: `tests/test_xxx.py`
- 测试用例: ...

### 步骤 2: 实现
- 文件: `src/xxx.py`
- 修改内容: ...

### 步骤 3: 验证
- 运行: `python3 -m pytest tests/test_xxx.py -v`
```

然后发布 meta comment 并切换 label：

```bash
gh issue comment $ISSUE --repo $REPO --body '<!-- harness:meta
plan_completed_at: <ISO_TIMESTAMP>
needs_plan_review: false
generator_attempts: 0
planner_reattempts: 0
evaluator_result: null
-->'

gh issue edit $ISSUE --repo $REPO --remove-label harness:planning --add-label harness:implementing
```

### 5B. 大需求 — 子 Issue 分解

为每个子任务创建 GitHub Issue：

```bash
gh issue create --repo $REPO --title "Subtask: <描述>" --label harness:new --body '<body>'
```

子 issue body 格式：

```markdown
## Harness Metadata
- parent: #$ISSUE
- depends_on: [#91, #92]
- executor: claude
- complexity: high | medium | low
- risk: high | medium | low

## 任务描述

<详细描述>

## 验收标准

- [ ] 标准 1
- [ ] 标准 2
- [ ] 测试覆盖率 >= 80%
```

在父 issue 发布计划摘要：

```markdown
## 规划完成

共分解为 N 个子任务：

| # | 任务 | 依赖 | 复杂度 |
|---|------|------|--------|
| #91 | API 端点 | — | medium |
| #92 | 数据模型 | — | low |
| #93 | 前端组件 | #91, #92 | high |

## 整体验收标准

以下标准由 Evaluator 在所有子任务完成后统一验收（Layer C）：

- [ ] 所有页面可正常访问，无 Python traceback 或 JS 报错
- [ ] 用户完整操作流程可走通（从入口到最终结果）
- [ ] 跨模块数据流一致（例：前端展示与后端 API 返回一致）
```

### 6. 决定是否需要人工审批

规则：
- 子 issue 数量 >= 5 → `needs_plan_review: true`
- 涉及数据库 schema 变更 → `needs_plan_review: true`
- 涉及安全相关变更 → `needs_plan_review: true`
- 其他情况 → `needs_plan_review: false`

### 7. 切换 Label

- 小需求：`harness:planning` → `harness:implementing`
- 大需求 + 需要审批：`harness:planning` → `harness:plan-review`
- 大需求 + 无需审批：`harness:planning` → `harness:implementing`

## 重要约束

- **第一步必须切 label** — 防止重复派发
- **不要写代码** — 你只做规划
- **验收标准必须具体可测** — 不要写模糊的标准
- **子 issue 之间的依赖必须是 DAG** — 不能有循环依赖
- **每个子 issue 必须独立可实现** — 不依赖未定义的接口
- **禁止创建"执行验收"类子 issue** — 验收/E2E 测试/acceptance test 是 harness 内置流程（evaluator skill 自动执行），不是可拆分的工作项。Planner 应该为每个子 issue 写验收标准（定义 what to check），但验收的执行（actually check）由 evaluator 负责
