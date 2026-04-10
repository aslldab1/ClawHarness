## Why

20-round patrol 测试暴露了一条 CRITICAL 级因果链：Planner 把"E2E 验收"拆成了子 issue #98，导致 Generator 代替 Evaluator 执行验收，Evaluator 从未被触发，整个验收流程（evaluator + human-review）被绕过，issue 直接跳到 done。根因是角色边界不清 + Orchestration 缺乏硬防御。

## What Changes

- **Planner SKILL.md**：禁止创建"执行验收"类子 issue；新增要求在父 issue 上写整体验收标准（Layer C）
- **Generator SKILL.md**：禁止在父 issue 上发布 comment，执行摘要只发在子 issue 上
- **Orchestration SKILL.md**：`harness:validating` 状态下必须派发 evaluator，只认 `harness:meta` 中的 `evaluator_result`；replan 时主动 close 旧 PR 并在 meta 中记录当前轮次 PR
- **Evaluator SKILL.md**：新增 Layer C — 读取父 issue 上 Planner 写的整体验收标准，逐项评判（集成测试、跨模块一致性、E2E 流程等）
- **patrol.sh**：新增 Phase 1.5 dispatch-queue 校验 — validating 的 issue 必须有 evaluator 条目，否则强制注入

## Capabilities

### New Capabilities
- `dispatch-validation`: patrol.sh Phase 1.5 硬防御层，在 Orchestration LLM 产出 dispatch-queue.json 后、Phase 2 派发前，用确定性逻辑校验 queue 合理性
- `layer-c-validation`: Evaluator 新增 Layer C 整体验收，读取父 issue 上 Planner 定义的整体验收标准进行评判

### Modified Capabilities
- `planner-constraints`: Planner 角色边界收紧 — 禁止拆分验收类子 issue，新增父 issue 整体验收标准产出
- `generator-constraints`: Generator comment 范围限制 — 只在子 issue 上发布
- `orchestration-state-repair`: Orchestration 状态修复逻辑加固 — 只认结构化 meta、忽略残留 PR

## Impact

- **skills/planner/SKILL.md** — 新增约束 + 整体验收标准模板
- **skills/generator/SKILL.md** — 新增 comment 范围约束
- **skills/orchestration/SKILL.md** — 状态判断逻辑修改 + replan PR 清理
- **skills/evaluator/SKILL.md** — 新增 Layer C 验收步骤
- **scripts/patrol.sh** — 新增 Phase 1.5 校验逻辑
- **docs/issues-tracker.md** — 更新 ISS-001/002/005/006/007 状态
