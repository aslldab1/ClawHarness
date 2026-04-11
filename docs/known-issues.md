# Known Issues

> 修改代码前先查阅此文件，了解目标模块的已知问题和缓解措施。每次修复后更新此文件。

## 模块: Orchestration

### ISS-001: Orchestration 跳过 Evaluator 直接到 done
- **状态**: 已修复
- **症状**: validating 状态下未派发 evaluator，直接跳到 done
- **根因**: Generator 在父 issue 上发布了 "验收报告" 格式 comment，Orchestration LLM 误判为 Evaluator 的验收报告
- **修复**: Orchestration SKILL.md 明确 validating 必须派发 evaluator；只认 harness:meta comment 中的 evaluator_result
- **教训**: LLM 判断不可靠，需要结构化标识（harness:meta）而非内容匹配

### ISS-002: 残留 PR MERGED 状态误导状态修复
- **状态**: 已修复
- **症状**: replan 后 Orchestration 看到旧 MERGED PR 误判为流程完成
- **根因**: replan 后未清理旧 PR，Orchestration 将旧 MERGED 状态作为"完成"证据
- **修复**: harness:meta 记录当前轮次 PR number，只认可该 PR
- **教训**: 跨轮次状态必须有明确的版本标识

## 模块: patrol.sh

### ISS-003: API ECONNRESET 导致连续空跑
- **状态**: 待修复 (O-3)
- **症状**: 连续 9 轮 orchestration 因 ECONNRESET 失败，无 dispatch-queue.json 产出
- **根因**: 网络/代理不稳定，claude -p API 调用连接被 reset
- **修复**: patrol.sh 对 claude -p 调用加 retry（失败后等 30s 重试 1 次）
- **教训**: 外部 API 调用必须有重试机制

### ISS-007: tee 进程残留卡死 patrol
- **状态**: 已修复 (P7)
- **症状**: patrol.sh 进程在 claude -p 退出后挂起
- **根因**: `| tee` 在 claude -p 退出后未及时收到 EOF，残留进程卡死
- **修复**: 替换为直接 file redirect (`> $LOG 2>&1`)
- **教训**: 避免在长运行进程后使用管道 tee

### ISS-008: list_harness_issues 使用 AND 逻辑导致零结果
- **状态**: 已修复
- **症状**: Python orchestrator 每轮返回 0 个 issue，无 dispatch
- **根因**: `gh issue list --label "a,b,c"` 是 AND 逻辑（要求同时具有所有 label），实际每个 issue 只有一个 harness label
- **修复**: 改为逐个 label 查询后去重
- **教训**: gh CLI 的 `--label` 参数是 AND 语义，不是 OR；多 label 查询必须分别请求

### ISS-009: 子 issue 被 leaf 规则和 dispatch_children 双重派发
- **状态**: 已修复
- **症状**: dispatch-queue.json 中同一子 issue 出现两次，generator 被重复执行
- **根因**: 子 issue 在 implementing 状态时，既被 `leaf_issue_implementing` 规则直接派发，又被父 issue 的 `has_open_implementing_children` → `dispatch_children` 再次派发
- **修复**: orchestrator.run() 增加 `(issue, child_issue, skill)` 去重
- **教训**: 多路径可达同一派发目标时必须在队列层去重

## 模块: Evaluator

### ISS-004: Stitch MCP generate_screen_from_text 高频 timeout
- **状态**: 已知 (外部依赖)
- **症状**: Stitch MCP 6 次调用全部 timeout
- **根因**: Stitch MCP 服务对复杂 prompt 响应时间超过 tool timeout
- **修复**: 外部依赖，Generator 自适应用 edit_screens 绕过
- **教训**: 外部服务 timeout 需要 fallback 策略

## 模块: Generator

### ISS-005: Generator 在父 issue 上发布验收格式 comment
- **状态**: 已修复
- **症状**: Generator 子任务在父 issue 发布了 Evaluator 专用格式的 "验收报告" comment
- **根因**: 子 issue 描述是"前端严格验收"，Generator 模仿 Evaluator 格式
- **修复**: Generator SKILL.md 约束子任务只能在子 issue 上发布 comment
- **教训**: Skill 间的输出格式必须隔离，避免格式混淆

### ISS-006: Planner 把"验收"拆成子 issue
- **状态**: 已修复
- **症状**: Planner 创建"E2E 验收"子 issue → Generator 代替 Evaluator 做验收
- **根因**: Planner 未区分 harness 内置流程（验收）和可拆分工作（代码实现）
- **修复**: Planner SKILL.md 增加硬约束禁止创建验收类子 issue；contract_validator 在 dispatch 前校验
- **教训**: Skill 输出必须有 schema 校验，不能信任 LLM 遵守规则

## 模块: patrol.sh (Phase 0)

### ISS-010: Phase 0 超时不检查子 issue 活跃度，误重置进行中的父 issue
- **状态**: 已修复
- **症状**: patrol 长时间未运行后（如几小时间隔），Phase 0 把子 issue 已全部完成的父 issue 强制回退到 harness:new，触发不必要的 re-plan
- **根因**: Phase 0 只检查父 issue 的 updatedAt，不检查子 issue 的活跃度。patrol 间隔 > 30min 时，父 issue 看起来"卡住"但实际子任务���在推进
- **修复**: Phase 0 在重置前检查子 issue updatedAt，如果有任何子 issue 在阈值���更新过则跳过重置
- **教训**: 超时判断需要考虑关联实体的活跃度，不能只看单一实体

## 模块: Contract Validator

### ISS-011: 前端任务合约校验过严，Planner 模板不匹配
- **状态**: 已修复
- **症状**: Planner 创建的前端子 issue 被 contract_validator 拦截（缺少 stitch_screens 或设计约束），但 issue body 实际有充分的设计上下文（执行上下文 section）
- **根因**: contract_validator 只认两个关键字（stitch_screens、设计约束）��但 Planner 使用完整 PRP 模板时把设计信息写在"执行上下文"section 中
- **修复**: contract_validator 扩展为接受 5 个关键字（stitch_screens、设计约束、执行上下文、Design Token、开��任务包）；Planner SKILL.md 增加显式提醒
- **教训**: 校验规则必须覆盖所有合法���板变体，而不仅仅是理想模板
