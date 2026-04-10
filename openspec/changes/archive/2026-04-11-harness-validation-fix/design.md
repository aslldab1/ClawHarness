## Context

ClawHarness 通过 4 个 Skill（orchestration、planner、generator、evaluator）驱动 GitHub Issue 到 PR 的自动化流水线。20-round patrol 测试暴露了验收流程被完全绕过的 CRITICAL 链条：

```
ISS-006 (Planner 拆出验收子 issue)
  → ISS-005 (Generator 在父 issue 发验收格式 comment)
    → ISS-001 (Orchestration 误判跳过 evaluator)
      ← ISS-002 (残留 MERGED PR 加速误判)
```

当前架构中，状态判断完全依赖 Orchestration LLM 的推理能力，没有确定性逻辑兜底。

**关键文件**：
- `skills/planner/SKILL.md` — 规划拆分逻辑
- `skills/generator/SKILL.md` — 代码生成 + comment 规则
- `skills/orchestration/SKILL.md` — 状态分析 + 调度决策
- `skills/evaluator/SKILL.md` — 两层验收（Layer A + Layer B）
- `scripts/patrol.sh` — 三阶段派发入口

## Goals / Non-Goals

**Goals:**
- 修复验收流程被绕过的 CRITICAL 链条（ISS-001/002/005/006）
- 建立双层防御：SKILL.md 约束（软）+ patrol.sh 校验（硬）
- 新增 Layer C 整体验收，补全父 issue 级验收标准缺失
- 确认 ISS-007 采用方案 A（仅父 issue 级 evaluator）

**Non-Goals:**
- 不实现子 issue 级 evaluator（ISS-007 方案 B/C）
- 不修复 ECONNRESET retry（ISS-003，暂缓）
- 不处理 Stitch MCP timeout（ISS-004，外部依赖）
- 不重构 patrol.sh 整体架构

## Decisions

### D1: Planner 角色边界 — 写标准但不拆验收任务

**决策**：Planner 可以（且应该）为每个子 issue 写验收标准，也必须在父 issue 上写整体验收标准。但禁止创建"执行验收/E2E 测试"类型的子 issue。

**理由**：验收标准的定义（what to check）是规划行为，属于 Planner。验收的执行（actually check）是验证行为，属于 Evaluator。#98 事故的根因是混淆了这两者。

**替代方案**：
- 允许验收子 issue 但改由 evaluator 执行 → 增加 orchestration 复杂度，需要识别子 issue 类型来选择 skill，拒绝
- 完全禁止 planner 写验收相关内容 → 丢失了有价值的整体验收标准，拒绝

### D2: Evaluator 新增 Layer C — 父 issue 整体验收

**决策**：Evaluator 在 Layer A（项目级 YAML 规则）和 Layer B（子 issue 级验收标准）之后，新增 Layer C — 读取父 issue 上 Planner 写的整体验收标准，逐项评判。

**信息流**：
```
Planner 产出:
├── 子 issue body → 子级验收标准（Layer B 输入）
└── 父 issue comment → 整体验收标准（Layer C 输入，新增）

Evaluator 执行:
├── Layer A: rules/ YAML → 项目级
├── Layer B: 子 issue body → 任务级
└── Layer C: 父 issue comment → 整体级（新增）
```

**理由**：填补了 Layer A（通用）和 Layer B（碎片化）之间的空白。整体验收标准覆盖集成测试、跨模块一致性、E2E 用户流程等，这些是单个子 issue 的验收标准无法覆盖的。

### D3: Generator comment 范围限制

**决策**：Generator 的执行摘要只发在子 issue 上，禁止在父 issue 上发布任何 comment。

**理由**：父 issue 的 comment 空间应仅供 Orchestration（harness:meta）、Evaluator（验收报告）、人工使用。Generator 在父 issue 发 comment 会污染 Orchestration 的判断输入。

### D4: Orchestration 状态判断加固 — 只认结构化 meta

**决策**：`harness:validating` 状态下，Orchestration 必须派发 evaluator。判断 evaluator 是否完成只认 `harness:meta` comment 中的 `evaluator_result` 字段，不基于任何其他 comment 内容推断。

**理由**：R17-R18 事故证明 LLM 会被 comment 格式误导。结构化 meta 是唯一可靠的状态信号。

### D5: 残留 PR 清理 — replan 时主动 close

**决策**：Orchestration 在处理 `/replan` 时，主动 close 旧 PR（已在 SKILL.md §3.5.2 实现）。同时在新轮次的 `harness:meta` 中记录当前 PR number，Orchestration 只认可 meta 中记录的 PR。

**理由**：ISS-002 证明残留的 MERGED PR 会误导状态修复逻辑。双重保险：主动清理 + 只认当前轮次 PR。

### D6: patrol.sh Phase 1.5 硬防御

**决策**：在 Phase 1（Orchestration）和 Phase 2（Dispatch）之间新增 Phase 1.5，用 shell/jq 确定性逻辑校验 dispatch-queue.json：

校验规则：
1. 查询所有 `harness:validating` 的 issue
2. 如果 queue 中没有对应的 evaluator 条目（也不是 implementing 回退），强制注入 evaluator 条目
3. 记录校验日志

**理由**：SKILL.md 是软防御（减少 LLM 犯错概率），Phase 1.5 是硬防御（即使 LLM 犯错也不会产生严重后果）。不依赖 LLM 判断，确保 validating 状态的 issue 一定会触发 evaluator。

## Risks / Trade-offs

**[R1] SKILL.md 约束可能被 LLM 忽略** → Phase 1.5 硬防御兜底。软防御降低犯错概率，硬防御保证不产生严重后果。两层互补。

**[R2] Layer C 增加 Evaluator 的 token 消耗** → 整体验收标准通常 5-10 条，增量 token 有限。相比 #98 用 Generator 做完整 E2E 验收的消耗，Layer C 更轻量。

**[R3] Phase 1.5 强制注入可能与 Orchestration 的回退决策冲突** → Phase 1.5 只在 queue 中完全缺少 validating issue 的处理时才介入。如果 Orchestration 已经决定回退到 implementing（合理的 evaluator fail 后重试），Phase 1.5 不干预。

**[R4] Planner 整体验收标准可能写得太模糊** → Planner SKILL.md 中提供模板和示例，要求标准必须是"具体可测"的（与子 issue 验收标准同等要求）。

## Open Questions

无 — 所有设计决策已在 explore 阶段与用户确认。
