## Why

ClawHarness 经过 3 轮迭代（#86 首次尝试 → #87 完整生命周期 → 20 轮 patrol 压测）暴露了系统性问题：Skill 间产出/输入没有合约校验（上游格式错误下游照单全收）、跨轮次上下文断裂（每轮新会话，子 issue body 不完整导致凭空实现）、Orchestration 基于 LLM 判断导致不确定性（跳过 Evaluator、误判状态）、验收规则缺失（前端页面不可用但标记 PASS）。

核心判断：86% 的问题可追溯到**设计不完整**（规则缺失 57% + 规则模糊 29%），而非 LLM 不可靠。需要一次系统性架构升级，同时产出完整的技术设计文档，在后续迭代中保持文档与代码同步更新。

## What Changes

- **Orchestration 确定性化**：核心调度逻辑从 LLM（`claude -p`）改为 Python 确定性代码，保留 LLM 仅用于异常恢复等需判断力的 fallback 场景
- **状态规则引擎**：分散在 SKILL.md / patrol.sh / human_review.py 中的状态转换规则统一到 YAML 配置 + Python 引擎，消除 Phase 1.5 硬编码补丁
- **Skill 合约校验**：dispatch 前增加确定性 schema 校验，阻断 "Planner 创建违禁 issue → Generator 错误执行" 链路
- **PRP 自包含子 issue**：采用 PRP 哲学重构 Planner 子 issue body 模板（按需求复杂度分级：简单任务精简模板，高复杂度强制完整 PRP），确保 Generator 无需回溯父 issue
- **Generator Pre-flight**：TDD 开始前执行上下文完整性自检，不足时主动停止而非凭空实现
- **验收可验证化**：验收标准强制附带检查方式，Evaluator 优先执行命令而非 LLM 判断；增加确定性前端检测
- **生命周期统一**：状态转换全部收归 Orchestration，Generator/Evaluator 不再越权操作
- **知识持续积累**：patrol 轮次摘要归档（Ralph 模式）、known-issues.md 知识库、CLAUDE.md 设计原则更新
- **技术设计文档体系**：产出总分结构的 HTML 技术方案文档，后续迭代自动更新

## Capabilities

### New Capabilities
- `orchestrator-engine`: Python 确定性编排引擎，替代 LLM Orchestration，包含状态规则引擎（YAML 驱动）和 dispatch 合约校验
- `skill-contracts`: Skill 间输入/输出合约定义与校验机制，包括 Planner 产出 schema、Generator pre-flight 检查、验收标准可验证性约束
- `knowledge-continuity`: 跨轮次知识积累体系，包括 patrol 摘要归档（Ralph 模式）、known-issues 知识库、CLAUDE.md 设计原则
- `design-docs`: 总分结构 HTML 技术方案文档体系，后续迭代自动同步更新

### Modified Capabilities
<!-- No existing specs to modify -->

## Impact

- **scripts/patrol.sh**: Phase 1 从 `claude -p` 改为 Python 脚本调用；Phase 1.5 移除（规则内置到引擎）；Phase 2 增加合约校验；末尾增加摘要归档
- **engine/**: 新增 `orchestrator.py`（编排引擎）、`state_engine.py`（状态规则加载/执行）、`contract_validator.py`（合约校验）
- **skills/**: 4 个 SKILL.md 全部更新 — Planner 增加 PRP 模板和分级规则、Generator 增加 Pre-flight、Evaluator 增加验证执行优先、Orchestration SKILL.md 大幅精简或移除
- **rules/state-transitions/**: 新增 YAML 状态转换规则目录
- **config/**: orchestration-claude.md 可能被精简或移除
- **docs/**: 新增 HTML 技术方案文档（总分结构）、known-issues.md 知识库
- **CLAUDE.md**: 增加确定性优先原则、知识库引用、Skill 修改规范
- **tests/**: 新增 orchestrator/state_engine/contract_validator 单元测试、Evaluator 集成测试
