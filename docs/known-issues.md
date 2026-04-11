# Known Issues

> 修改代码前先查阅此文件，了解目标模块的已知问题和缓解措施。每次修复后更新此文件。
> 每条纪要控制在 100 字以内，包含时间、问题影响、解决状态、解决方案。详细现场复盘见对应的 `docs/issues/ISS-NNN.md`。

---

### ISS-001 [已修复] Orchestration 跳过 Evaluator 直接到 done
**2026-04-08** | Generator 在父 issue 发布了验收格式 comment，Orchestration LLM 误判为 Evaluator 报告，跳过验收直接进入 done。修复：引入 harness:meta 结构化标识，只认 evaluator_result 字段。→ [现场复盘](issues/ISS-001.md)

### ISS-002 [已修复] 残留 PR MERGED 状态误导状态修复
**2026-04-08** | replan 后旧 MERGED PR 未清理，Orchestration 将其误判为流程完成证据。修复：harness:meta 记录当前轮次 PR number，只认可当轮 PR。→ [现场复盘](issues/ISS-002.md)

### ISS-003 [已修复] API ECONNRESET 导致连续空跑
**2026-04-09** | 网络不稳定导致 claude -p 连接被 reset，连续 9 轮 orchestration 失败无产出。修复：patrol.sh 对 claude -p 调用加 retry（失败后 30s 重试 1 次）。→ [现场复盘](issues/ISS-003.md)

### ISS-004 [已知-外部依赖] Stitch MCP generate_screen_from_text 高频 timeout
**2026-04-09** | Stitch MCP 服务对复杂 prompt 响应超时，6 次调用全部失败。外部依赖无法直接修复，Generator 自适应用 edit_screens 绕过。→ [现场复盘](issues/ISS-004.md)

### ISS-005 [已修复] Generator 在父 issue 上发布验收格式 comment
**2026-04-09** | 子 issue 描述含"验收"关键词，Generator 模仿 Evaluator 格式在父 issue 发 comment，导致 ISS-001。修复：Generator SKILL.md 约束只能在子 issue 发 comment。→ [现场复盘](issues/ISS-005.md)

### ISS-006 [已修复] Planner 把"验收"拆成子 issue
**2026-04-09** | Planner 创建"E2E 验收"子 issue，Generator 代替 Evaluator 执行验收。修复：Planner SKILL.md 禁止创建验收类子 issue + contract_validator dispatch 前校验。→ [现场复盘](issues/ISS-006.md)

### ISS-007 [已修复] tee 进程残留卡死 patrol
**2026-04-10** | `| tee` 管道在 claude -p 退出后未收到 EOF，残留进程导致 patrol.sh 挂起。修复：替换为直接 file redirect (`> $LOG 2>&1`)。→ [现场复盘](issues/ISS-007.md)

### ISS-008 [已修复] list_harness_issues 使用 AND 逻辑导致零结果
**2026-04-11** | `gh issue list --label "a,b,c"` 是 AND 语义，每个 issue 只有一个 harness label，查询永远返回空。修复：逐个 label 查询后按 issue number 去重。→ [现场复盘](issues/ISS-008.md)

### ISS-009 [已修复] 子 issue 被 leaf 规则和 dispatch_children 双重派发
**2026-04-11** | 子 issue 在 implementing 状态时被两条路径同时派发 generator（leaf 规则 + 父 issue dispatch_children）。修复：orchestrator.run() 增加 (issue, child_issue, skill) 去重。→ [现场复盘](issues/ISS-009.md)

### ISS-010 [已修复] Phase 0 超时误重置有活跃子 issue 的父 issue
**2026-04-12** | patrol 间隔数小时后，Phase 0 把子 issue 已全部完成的父 issue 强制回退 harness:new，浪费进度。修复：重置前检查子 issue updatedAt，有近期活跃则跳过。→ [现场复盘](issues/ISS-010.md)

### ISS-011 [已修复] 前端任务合约校验过严，Planner 模板不匹配
**2026-04-12** | contract_validator 只认 stitch_screens/设计约束，但 Planner 用执行上下文 section 承载设计信息，导致合法子 issue 被 blocked。修复：扩展为 5 个关键字匹配。→ [现场复盘](issues/ISS-011.md)

### ISS-012 [已修复] reopen_failed_children 未真正 reopen 导致 validating⇄implementing 死循环
**2026-04-12** | Evaluator FAIL 后 orchestrator 触发 evaluator_fail_retry，但 _reopen_failed_children 只 add_comment 没调 gh issue reopen，子 issue 仍为 CLOSED；下一轮立即匹配 all_children_closed 把父 issue 推回 validating，再派发 evaluator，无限循环且无修复工作。修复：补 reopen_issue 调用。→ [现场复盘](issues/ISS-012.md)
