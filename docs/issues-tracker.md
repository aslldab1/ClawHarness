# ClawHarness Issue Tracker

持续跟踪 harness 运行中发现的问题。每次 patrol 跑完后补充新发现。

**最近更新**: 2026-04-11
**数据来源**: 20-round patrol on aslldab1/Claw-Coach #87

---

## Open Issues

### ISS-001: Orchestration 跳过 Evaluator 和 Human Review 直接到 done

- **严重性**: CRITICAL
- **发现轮次**: R17-R18 (2026-04-10)
- **状态**: resolved (harness-validation-fix)
- **根因**: Generator #98（E2E 验收子任务）在父 issue #87 上发布了 "验收报告 PASS" 格式的 comment。Orchestration LLM 把这个 generator 的 comment 误判为 Evaluator 的验收报告，跳过了 evaluator 派发。加上残留 PR #92 已 MERGED，orchestration 做了错误的 "状态修复" 直接从 validating → done。
- **影响**: 整个验收流程被绕过 — evaluator 从未派发，human-review 从未进入。违反 CLAUDE.md 核心规则。
- **修复方案**:
  1. Orchestration SKILL.md 明确：`harness:validating` 状态下**必须**派发 evaluator skill，不能基于 comment 内容推断 evaluator 已完成
  2. 增加结构化判断：只有 `harness:meta` comment 中包含 `evaluator_result: pass/fail` 且 comment 时间在当前轮次内才算验收完成
  3. Generator SKILL.md 禁止子任务在父 issue 上发布 "验收报告" 格式 comment（避免混淆）
- **关联**: ISS-002, ISS-005

### ISS-002: 残留 PR MERGED 状态误导 Orchestration 状态修复

- **严重性**: HIGH
- **发现轮次**: R18 (2026-04-10)
- **状态**: resolved (harness-validation-fix)
- **根因**: PR #92 是 /replan 之前的旧 PR，已经 MERGED。replan 后新一轮应该创建新 PR，但 orchestration 看到旧 PR MERGED 就当成 "流程完成" 的证据，加速了 ISS-001 的误判
- **影响**: 与 ISS-001 叠加导致跳过验收
- **修复方案**:
  1. Orchestration 在 replan 后应忽略 replan 时间点之前的 PR
  2. 或在 `harness:meta` comment 里记录当前轮次的 PR number，只认可该 PR
  3. replan 时 orchestration 应该 close 旧 PR（而不是留着 MERGED 状态）

### ISS-003: API ECONNRESET 导致连续 9 轮空跑

- **严重性**: HIGH
- **发现轮次**: R7-R15 (2026-04-10)
- **状态**: open
- **根因**: 网络/代理不稳定，`claude -p` API 调用时连接被 reset。连续 9 轮 orchestration 全部因 ECONNRESET 失败，没有产出 dispatch-queue.json
- **影响**: 浪费约 45 分钟。Phase 0 hard timeout 没触发（因为 issue updatedAt 被 generator comment 刷新过）
- **修复方案**:
  1. patrol.sh 对 `claude -p` 调用加 retry（失败后等 30s 重试 1 次）
  2. 或在外层 patrol-20rounds.sh 级别对 ECONNRESET 检测后立即重试本轮

### ISS-004: Stitch MCP generate_screen_from_text 高频 timeout

- **严重性**: MEDIUM
- **发现轮次**: R3 (2026-04-10)
- **状态**: open (external dependency)
- **根因**: Stitch MCP 服务对复杂 prompt 的响应时间超过 claude -p 的 tool timeout。6 次调用全部 timeout（3 并行 + 2 串行 + 1 简化 prompt）
- **影响**: R3 耗时 31 分钟（正常应 15 分钟）。Generator 自适应用 edit_screens 绕过
- **修复方案**: 外部依赖问题，harness 无法直接修复。Generator 的自适应能力良好，无需 harness 侧改动

### ISS-005: Generator 在父 issue 上发布验收格式 comment（信息污染）

- **严重性**: MEDIUM
- **发现轮次**: R16 (2026-04-10)
- **状态**: resolved (harness-validation-fix)
- **根因**: Generator #98 的子 issue 描述是 "前端严格验收"，所以它在 #87 上发了一个标题为 "验收报告" 的 comment，格式与 Evaluator 的验收报告完全一致。Orchestration LLM 无法区分来源
- **影响**: ISS-001 的直接诱因
- **修复方案**:
  1. Generator SKILL.md 增加约束：子任务执行摘要**只能发在子 issue 上**，禁止在父 issue 上发布
  2. 或至少禁止使用 "验收报告" 标题和表格格式（Evaluator 专用格式）

### ISS-006: Planner 把"验收"拆成子 issue，导致 Generator 代替 Evaluator 做验收

- **严重性**: CRITICAL (设计缺陷)
- **发现轮次**: 回溯分析（R6, R16）
- **状态**: resolved (harness-validation-fix)
- **根因**: Planner 在拆子 issue 时把 "E2E 验收" 拆成了 #98 子 issue。Orchestration 按正常流程把 #98 派发给 generator skill 执行。这导致：
  1. **角色混乱** — generator（运动员）去做了 evaluator（裁判）的验收工作
  2. **Evaluator 被架空** — evaluator 只在所有子 issue close + 父 issue 切到 `harness:validating` 时触发，但 #98 本身就是最后一个子 issue，形成逻辑矛盾：evaluator 等 #98 close 才能跑，而 #98 的内容就是"做验收"
  3. **之前的子 issue (#93-#97) 没有触发 evaluator** — 因为只要 #98 没 close，父 issue 就一直是 `harness:implementing`
  4. **Harness 原生的两层验收（Layer A + Layer B）被完全架空** — generator 做完自己的"验收"就 close 了 #98，然后 orchestration 误判直接跳到 done（ISS-001）
- **影响**: ISS-001 的**设计层面根因**。即使修复了 ISS-001（强制派发 evaluator），只要 planner 能把验收拆成子 issue，generator 就会在 evaluator 之前做一遍"伪验收"，造成流程混乱和 token 浪费
- **修复方案**:
  1. Planner SKILL.md 增加硬约束：**禁止把验收/测试/E2E 拆成子 issue** — 验收是 harness 内置流程（evaluator skill），不是可拆分的工作项
  2. Orchestration SKILL.md 增加防御：如果子 issue 标题/描述包含"验收""E2E 测试""acceptance test"等关键词，拒绝派发并报错
  3. 重新审视 planner 的 prompt：明确哪些是 generator 的工作（写代码、实现功能），哪些是 harness 内置流程（验收、人工审核）
- **关联**: ISS-001（直接后果）, ISS-005（信息污染是 #98 generator 做验收的副产品）

---

### ISS-007: 子 issue 级 Evaluator 缺失 — 设计决策分析

- **严重性**: DESIGN DECISION（非 bug，需明确架构选择）
- **发现轮次**: 回溯分析
- **状态**: resolved — 采用方案 A（仅父 issue 级 Evaluator），新增 Layer C 整体验收补全覆盖
- **现状**: 子 issue 只执行 generator，不执行 evaluator。Evaluator 仅在父 issue 切到 `harness:validating` 后触发一次（end-of-run）
- **参考**: [Anthropic Harness Design for Long-Running Apps](https://www.anthropic.com/engineering/harness-design-long-running-apps)
- **三种方案对比**:

  **方案 A: 仅父 issue 级 Evaluator（当前设计意图，推荐）**
  - 优势：简单、token 开销低、evaluator 能看到完整集成结果、符合 Anthropic 文章 Opus 4.6 简化方向（"end-of-run evaluation"）
  - 劣势：错误在最后才发现修复成本高、fail 时不清楚是哪个子 issue 的问题
  - 适用：子 issue 大多是中间产物（design system、原型、代码包），不具备独立验收条件

  **方案 B: 每个子 issue 都跑 Evaluator**
  - 优势：早发现早修复、符合 Anthropic 文章 "per-sprint evaluation" 模式
  - 劣势：token 成本翻倍、流程复杂度大增、中间产物难以独立验收
  - Anthropic 文章结论："evaluator is not a fixed yes-or-no decision, it is worth the cost when the task sits beyond what the current model does reliably solo"

  **方案 C: 选择性子 issue Evaluator**
  - 优势：平衡成本和质量，只在有独立可验证产出的子 issue 上跑
  - 劣势：需定义"什么时候跑 sub-evaluator"的标准，增加判断负担
  - 可作为方案 A 的升级路径

- **决策建议**: 先采用方案 A，修好 ISS-001 和 ISS-006 让 evaluator 能正常跑起来。观察 evaluator 的验收质量后，如果 fail 率高且原因总是可追溯到特定子 issue，再升级到方案 C。核心原则（引用 Anthropic）："Every component in a harness encodes an assumption about what the model can't do on its own" — 复杂度应跟踪实际能力差距
- **关联**: ISS-006（前置问题，必须先修）, ISS-001（evaluator 从未触发）

---

## Resolved Issues

（暂无 — 上述问题均待修复）

---

## Previously Fixed (from preflight-audit)

以下问题在 20-round 测试之前已修复，本轮验证有效：

| ID | 描述 | 修复 commit | 本轮验证 |
|----|------|-------------|----------|
| P7 | tee orphan 阻塞 patrol 进程 | 7e69d45 | ✅ R1-R20 无阻塞 |
| G2 | close 子 issue 前未切 label | 1183708 | ✅ R1-R5 generator 正确切 label |
| E1 | evaluator branch fallback | 959fdcf | 未触发（evaluator 未派发） |
| S5 | HR slash commands | 多个 commit | ✅ /replan 正确解析执行 |
| P1 | worktree branch mismatch | ensure_worktree() | ✅ R1 正确创建 worktree |

---

## Notes

- 每轮 patrol 的标准输出在 `workspace/rounds/round-{N}.log`
- 详细 skill 日志在 `workspace/logs/{skill}-{issue}-{timestamp}.log`
- 追踪文档路径: `docs/issues-tracker.md`（提交到仓库，持续更新）
