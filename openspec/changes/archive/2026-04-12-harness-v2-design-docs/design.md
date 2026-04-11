## Context

ClawHarness 是 Claude Code 插件，自动化 GitHub Issue → PR 流水线。当前架构使用 4 个 Skill（orchestration/planner/generator/evaluator），由 patrol.sh 调度，通过 `claude -p` 执行 LLM 会话。

经过 3 轮生产验证，暴露两类系统性问题：
1. **不确定性过高**：Orchestration 决策（确定性逻辑）用 LLM 执行，导致跳过 Evaluator（ISS-001）、误判状态、创建违禁 issue
2. **上下文断裂**：每轮 patrol 新会话，Skill 间无合约校验，子 issue body 常常不完整

用户反馈明确三个约束：
- O-1 comment: Orchestration 转 Python 时需保留 LLM fallback 用于异常恢复
- S-1 comment: PRP 模板按需求复杂度分级（简单任务精简，高复杂度必须完整）
- S-2 comment: 确认 Evaluator 在父 issue 上执行验收（不创建子 issue），合约校验需阻断 Planner 误创建验收类子 issue

## Goals / Non-Goals

**Goals:**
1. Orchestration 核心决策链确定性化（Python），异常场景保留 LLM 判断力
2. Skill 间合约有确定性校验，阻断错误路由
3. Generator 拿到的子 issue 是自包含的（PRP 哲学），无需回溯父 issue
4. 验收标准可机器验证，Evaluator 优先执行命令而非 LLM 判断
5. 跨轮次知识不丢失（patrol 摘要、known-issues 知识库）
6. 产出总分结构 HTML 技术方案文档，后续迭代自动同步

**Non-Goals:**
- 不重写 patrol.sh 为 Python（保持 shell 作为 orchestration 的胶水层）
- 不改变 GitHub Issue label 状态机的 7 个状态定义
- 不实现并行 Generator 派发（保持串行，G-2 deferred）
- 不改变 Planner 对"大需求 vs 小需求"的判断方式（P-1/P-2 deferred）
- 不重写 Evaluator T1-T4 前端验收系统（只增强确定性底线）

## Decisions

### D-1: Orchestration 混合模式（Python 主路径 + LLM 异常恢复）

**选择**: Python 确定性代码处理所有可枚举的状态转换；对于无法匹配任何规则的异常状态，fallback 到 LLM 生成恢复建议。

**替代方案**:
- A) 100% Python，无 LLM — 风险是遇到未预见的状态组合时直接 blocked
- B) 保持 LLM 为主，Python 为 guard — 当前架构的加强版，不解决根因

**理由**: 用户 O-1 comment 指出需保留 LLM 空间。混合模式覆盖 95%+ 确定性场景，5% 异常场景由 LLM 分析后生成建议（写入 progress.log），人工审核后执行。

**实现**:
```
engine/orchestrator.py:
  def decide(issue) -> Decision:
      # 1. 状态规则引擎匹配（确定性）
      decision = state_engine.match(issue)
      if decision:
          return decision
      
      # 2. 无匹配规则 → 标记为需 LLM 分析
      return Decision(action="llm_fallback", reason="no matching rule")

patrol.sh Phase 1:
  # 主路径: Python
  python3 -m engine.orchestrator --repo $REPO --work-dir $WORK_DIR
  
  # 如果 dispatch-queue 中有 llm_fallback 条目:
  # 调用 claude -p 仅处理这些异常 issue
```

### D-2: 状态规则引擎 YAML 格式

**选择**: 每个状态一个 YAML 文件，条件-动作模式。

```yaml
# rules/state-transitions/validating.yaml
state: harness:validating
transitions:
  - name: evaluator_pass
    conditions:
      - meta.evaluator_result == "pass"
    actions:
      - set_label: harness:human-review
      - dispatch: evaluator  # push + draft PR
      
  - name: evaluator_fail_retry
    conditions:
      - meta.evaluator_result == "fail"
      - meta.generator_attempts < 3
    actions:
      - set_label: harness:implementing
      - reopen_failed_children: true
      
  - name: no_evaluator_result
    conditions:
      - meta.evaluator_result is null
    actions:
      - dispatch: evaluator
      # 这条规则替代了 Phase 1.5 硬编码
```

**理由**: 与现有 `rules/` 目录的 YAML 验收规则保持一致的范式。新增规则只需添加 YAML 文件。

### D-3: Planner PRP 模板分级

**选择**: 按需求复杂度分两级模板。

| 复杂度 | 判断标准 | 模板级别 |
|--------|----------|----------|
| 简单（bugfix/小 feature） | 单文件修改、无新依赖、预计 1 个子 issue | **精简模板**: 任务描述 + 验收标准（带检查方式） |
| 高复杂度 | 多模块、多文件、前端、新依赖 | **完整 PRP**: CONTEXT + PATTERNS + GOTCHAS + VALIDATE（全部必填） |

**理由**: 用户 S-1 comment 明确要求分级。简单 bugfix 不需要 PATTERNS TO MIRROR 和 GOTCHAS section，强制要求反而增加 Planner 负担和出错概率。

**判断位置**: Planner Step 4（评估规模）已有大小需求判断，在此基础上决定用哪个模板。

### D-4: Evaluator 执行原则（不创建子 issue）

**选择**: Evaluator 始终在父 issue 上执行验收，不创建任何子 issue。合约校验层阻断 Planner 创建 "验收/评测" 类子 issue。

**理由**: 用户 S-2 comment 确认沿用现有方案。验收是 harness 内置流程（Planner SKILL.md L204 已有此禁令），合约校验是确定性执行该禁令。

### D-5: 技术方案文档结构

**选择**: 总分结构，1 个总览 HTML + N 个子模块 HTML，共享样式和导航。

```
docs/
  design/
    index.html              # 总览: 架构图、状态机、模块关系
    orchestrator-engine.html # 子模块: 编排引擎详细设计
    skill-contracts.html     # 子模块: Skill 合约体系
    evaluator-pipeline.html  # 子模块: 验收流水线
    knowledge-system.html    # 子模块: 知识积累体系
    _shared.css              # 共享样式
    _shared.js               # 共享导航和 Canvas 绘图工具
```

**理由**: 单文件 HTML（当前 harness-retrospective.html 已超 1200 行）不利于维护和局部更新。拆分后，每个子模块文档可以独立更新。

**自动更新机制**: CLAUDE.md 第 6 条原则要求 "每次更新代码后必须执行 /everything-claude-code:update-docs"。在该 skill 中增加对 `docs/design/` 的同步检查。

### D-6: 生命周期转换统一

**选择**: Generator 移除 Step 8（不再负责 implementing→validating 转换），Evaluator 移除重开子 issue 的逻辑。所有状态转换由 Orchestration（Python）在每轮 patrol 中统一处理。

**理由**: 当前双重所有权（Generator Step 8 + Orchestration 都能触发 validating 转换）是竞态和混乱的根源。

**影响**:
- Generator: 只负责实现代码、关闭自己的子 issue（label 切到 harness:done）
- Evaluator: 只负责验收、写报告和 meta。不切 label、不重开子 issue
- Orchestration Python: 检测 "所有子 issue 关闭 → 切 validating"、"evaluator FAIL → 重开子 issue → 切 implementing"

## Risks / Trade-offs

**[R1] LLM fallback 可能成为逃逸口** → Mitigation: progress.log 记录所有 fallback 触发，每轮 patrol 摘要中高亮 fallback 次数。如果某类 fallback 频繁出现，说明应该新增确定性规则。

**[R2] YAML 规则引擎复杂度** → Mitigation: 初期只实现简单条件匹配（==, <, >, is null），不做表达式引擎。复杂条件用 Python 函数注册。

**[R3] PRP 模板增加 Planner 输出长度** → Mitigation: 高复杂度模板增加的 token 约 500-1000，在 Planner（opus model）的上下文窗口内完全可控。精简模板与当前格式差异不大。

**[R4] 合约校验误阻** → Mitigation: 校验规则从保守开始（只检查必需 section 和禁止关键词），逐步增加。校验失败切 blocked 而非静默丢弃，人工可快速修复。

**[R5] Generator Pre-flight 导致更多 NEEDS_CONTEXT 停止** → Mitigation: 这是正确行为（暴露问题而非隐藏）。S-5 父 issue 上下文自动注入作为 fallback 减少实际停止频率。

## Migration Plan

分 4 个阶段增量交付，每阶段独立可用：

**Phase 1: 基础设施**（无行为变更）
- 创建 `engine/orchestrator.py` + `engine/state_engine.py` + YAML 规则文件
- 创建 `engine/contract_validator.py`
- 创建 `docs/known-issues.md` + 更新 CLAUDE.md
- 单元测试全覆盖
- patrol.sh 不改动，新代码与旧流程并行存在

**Phase 2: 切换 Orchestration**
- patrol.sh Phase 1 切换到 Python orchestrator
- 移除 Phase 1.5（规则已内置）
- 保留 LLM fallback 路径
- 在测试 repo 上验证完整流程

**Phase 3: Skill 合约与 PRP**
- 更新 Planner SKILL.md（PRP 模板分级）
- 更新 Generator SKILL.md（Pre-flight 检查）
- 更新 Evaluator SKILL.md（验证执行优先）
- patrol.sh Phase 2 增加合约校验

**Phase 4: 文档与知识体系**
- 产出 `docs/design/` HTML 文档体系
- patrol 摘要归档机制
- Evaluator 集成测试

**回滚策略**: 每个 Phase 的 patrol.sh 改动都有开关（环境变量 `HARNESS_USE_PYTHON_ORCH=1`），可以随时回退到 LLM Orchestration。

## Open Questions

1. ~~O-1: Python 能否 100% 覆盖？~~ → 已决定：混合模式（D-1）
2. ~~S-1: PRP 是否对所有需求强制？~~ → 已决定：分级（D-3）
3. ~~S-2: Evaluator 创建子 issue 还是在父 issue 执行？~~ → 已决定：父 issue 执行（D-4）
4. **Phase 0 超时检测（A-2）的具体阈值**：当前 30 分钟是否合理？高复杂度子 issue 可能需要更长时间。建议改为可配置（默认 30 分钟，YAML 规则中可覆盖）。
