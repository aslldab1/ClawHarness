## 1. Planner 约束 + Layer C 标准模板

- [x] 1.1 在 `skills/planner/SKILL.md` 的"重要约束"章节新增：禁止创建"执行验收/E2E 测试/acceptance test"类型的子 issue，验收执行是 harness 内置流程（evaluator skill）
- [x] 1.2 在 `skills/planner/SKILL.md` 的 5B 大需求路径中，父 issue 计划摘要 comment 模板新增 `## 整体验收标准` section，要求至少包含一条跨子 issue 的集成级验收标准，标准必须具体可测
- [x] 1.3 验证 5A 小需求路径不受影响（不要求整体验收标准）

## 2. Generator comment 范围限制

- [x] 2.1 在 `skills/generator/SKILL.md` 的"重要约束"章节新增：执行摘要只发在子 issue 上，禁止在父 issue 上发布任何 comment
- [x] 2.2 在 step 6（Commit 和报告）中明确 comment target 为子 issue，移除任何可能在父 issue 上发 comment 的歧义

## 3. Orchestration 状态判断加固

- [x] 3.1 在 `skills/orchestration/SKILL.md` 的状态修复表（§3）中，`harness:validating` 行增加明确规则：只认 `harness:meta` 中的 `evaluator_result` 字段，禁止基于其他 comment 内容推断 evaluator 完成
- [x] 3.2 在决策表（§4）中，`harness:validating` 行增加注释：如果 meta 中没有 evaluator_result，必须派发 evaluator，不得跳过
- [x] 3.3 在 `harness:meta` 字段列表（§2）中新增 `current_pr` 字段说明，evaluator 创建 Draft PR 时记录 PR number
- [x] 3.4 在状态修复逻辑中增加：Orchestration 检查 PR 状态时只使用 meta 中的 `current_pr`，忽略通过分支名搜索到的其他 PR

## 4. Evaluator 新增 Layer C

- [x] 4.1 在 `skills/evaluator/SKILL.md` 中 Layer B（§4）之后新增 Layer C 章节：读取父 issue 上 Planner 的计划摘要 comment 中的 `## 整体验收标准`，逐项评判
- [x] 4.2 在验收报告模板（§6）中新增 `### Layer C — 整体验收` section，格式为表格：标准 | 结果 | 理由
- [x] 4.3 Layer C 失败时行为与 Layer A/B 一致：整体结果为 FAIL
- [x] 4.4 如果父 issue 没有 `## 整体验收标准`，Layer C 跳过（向后兼容小需求）

## 5. patrol.sh Phase 1.5 硬防御

- [x] 5.1 在 `scripts/patrol.sh` Phase 1 和 Phase 2 之间新增 Phase 1.5 代码块
- [x] 5.2 Phase 1.5 逻辑：查询所有 `harness:validating` 的 open issue，检查 dispatch-queue.json 中是否有对应的 evaluator 或 generator（回退）条目
- [x] 5.3 如果 validating issue 缺少条目，强制注入 evaluator 条目（repo、issue、branch、action、skill、model）
- [x] 5.4 注入时打印日志 `[patrol] Phase 1.5: Force-injected evaluator for validating issue #N`
- [x] 5.5 如果 queue 中已有对应 generator 条目（合法回退），不干预

## 6. 文档更新

- [x] 6.1 更新 `docs/issues-tracker.md`：ISS-001 状态改为 resolved（修复 commit），ISS-002 同理
- [x] 6.2 更新 `docs/issues-tracker.md`：ISS-005 状态改为 resolved，ISS-006 同理
- [x] 6.3 更新 `docs/issues-tracker.md`：ISS-007 决策记录为"采用方案 A"
