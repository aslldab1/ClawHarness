## 1. 基础设施 — 知识库与 CLAUDE.md (Phase 1a)

- [x] 1.1 创建 `docs/known-issues.md`，按模块（Orchestration/Planner/Generator/Evaluator/patrol.sh）分组，迁移 `docs/issues-tracker.md` 中的 7 条已知问题（ISS-001 ~ ISS-007），每条包含 [症状] [根因] [修复] [教训]
- [x] 1.2 更新 CLAUDE.md：增加开发原则 "迭代 harness Skill 前必须先阅读 docs/known-issues.md"
- [x] 1.3 更新 CLAUDE.md：增加 "确定性优先" 设计原则（能用确定性代码实现的逻辑，不要用 LLM 判断）
- [x] 1.4 更新 CLAUDE.md：增加 Skill 修改规范（修改前查 known-issues、修改后记录、MUST/MUST NOT 分类、400 行阈值）

## 2. 状态规则引擎 (Phase 1b)

- [x] 2.1 创建 `rules/state-transitions/` 目录结构，为每个 harness 状态创建 YAML 文件：`new.yaml`, `implementing.yaml`, `validating.yaml`, `human-review.yaml`, `plan-review.yaml`
- [x] 2.2 实现 `engine/state_engine.py`：加载 YAML 规则，条件匹配（==, <, >, is null），返回 actions 列表。支持 `meta.*` 字段引用
- [x] 2.3 为 `engine/state_engine.py` 编写单元测试（覆盖率 >= 80%）：规则加载、条件匹配、first-match 语义、无匹配返回 None
- [x] 2.4 将当前 Orchestration SKILL.md 决策表（L260-284）和 Phase 1.5 逻辑翻译为 YAML 规则，确保覆盖所有已知状态转换

## 3. 合约校验层 (Phase 1c)

- [x] 3.1 实现 `engine/contract_validator.py`：`validate_for_generator(title, body)` 函数，检查禁止关键词、必需 section、前端设计约束、模糊验收标准
- [x] 3.2 为 `engine/contract_validator.py` 编写单元测试（覆盖率 >= 80%）：各种 PASS/FAIL 场景，包括边界 case（空 body、只有部分 section、标题包含禁止词的变体）

## 4. Python Orchestrator (Phase 1d)

- [x] 4.1 实现 `engine/orchestrator.py`：读取 issue 列表（调用 `gh` CLI）→ 解析 harness:meta → 调用 state_engine 匹配规则 → 调用 contract_validator 校验 → 输出 dispatch-queue.json
- [x] 4.2 实现 LLM fallback 路径：无匹配规则时输出 `action: "llm_fallback"` 条目，写入 progress.log
- [x] 4.3 实现 `/approve-plan` 命令识别：在 `engine/human_review.py` 中增加对 plan-review 状态的 `/approve-plan` 解析
- [x] 4.4 为 `engine/orchestrator.py` 编写单元测试（覆盖率 >= 80%）：正常流转、异常状态、fallback 触发、合约校验拦截
- [x] 4.5 实现 Phase 0 增强：超时检测前额外检查子 issue 的 updatedAt，子 issue 有近期活动则跳过重置

## 5. patrol.sh 改造 (Phase 2)

- [x] 5.1 patrol.sh Phase 1 切换到 `python3 -m engine.orchestrator`，增加 `HARNESS_USE_PYTHON_ORCH` 环境变量开关（默认 1）
- [x] 5.2 移除 Phase 1.5 代码块（validating force-inject evaluator 逻辑已内置到 YAML 规则）
- [x] 5.3 Phase 2 dispatch 前增加合约校验调用：`python3 -c "from engine.contract_validator import validate_for_generator; ..."`，校验失败时跳过 dispatch 并切 label 到 blocked
- [x] 5.4 增加网络重试：wrap `claude -p` 调用，exit code 非零时 sleep 30 && retry 一次
- [x] 5.5 增加父 issue 上下文注入：generator 分支中，从子 issue body 提取 parent number，拉取父 issue 摘要注入 prompt
- [x] 5.6 增加轮次摘要归档：patrol.sh 末尾生成结构化摘要，append 到 `$WORK_DIR/progress.log`，同时写 `$WORK_DIR/archive/summary-$TS.json`

## 6. Skill 更新 (Phase 3)

- [x] 6.1 更新 Planner SKILL.md：增加 PRP 分级模板（简单任务精简模板 + 高复杂度完整 PRP 模板），增加自检步骤，验收标准强制 `→ 验证:` 格式
- [x] 6.2 更新 Generator SKILL.md：增加 Step 2.5 Pre-flight Context Check（上下文完整性自检，缺失时 NEEDS_CONTEXT 退出），明确 Evaluator 反馈读取位置（子 issue 最新 comment + 父 issue harness:meta last_fail_reason）
- [x] 6.3 更新 Generator SKILL.md：移除 Step 8（父 issue implementing→validating 转换），Generator 只负责关闭自己的子 issue
- [x] 6.4 更新 Evaluator SKILL.md：增加确定性前端检测（console.error 计数、dead link 检查），验收标准优先执行 `→ 验证:` 指定的命令
- [x] 6.5 更新 Evaluator SKILL.md：移除重开子 issue 的逻辑（收归 Orchestration）
- [x] 6.6 更新 `engine/rule_executor.py`：支持 YAML 规则中的 `timeout` 字段，覆盖默认 300 秒
- [x] 6.7 精简或归档 Orchestration SKILL.md：核心逻辑已迁移到 Python，SKILL.md 仅保留 LLM fallback 场景的指令

## 7. Evaluator 集成测试 (Phase 3b)

- [x] 7.1 创建测试 fixture：小型 Streamlit 应用 + mock GitHub issue 数据
- [x] 7.2 实现 Evaluator 集成测试：验证 Layer A (validator.py)、Layer B (sub-issue criteria)、frontend_smoke.py、T1 (axe_audit.py) 能在 CI 中正常执行
- [x] 7.3 将集成测试加入 CI pipeline（GitHub Actions 或本地 pytest 标记）

## 8. 技术方案文档体系 (Phase 4)

- [x] 8.1 创建 `docs/design/_shared.css`：暗色主题样式（复用 harness-retrospective.html 的配色方案）
- [x] 8.2 创建 `docs/design/_shared.js`：共享导航栏组件、Canvas 绘图工具函数、反馈 Prompt 生成器
- [x] 8.3 创建 `docs/design/index.html`：总览页面，包含项目架构图（Canvas）、状态机图（Canvas）、模块关系图、到各子模块页面的导航链接
- [x] 8.4 创建 `docs/design/orchestrator-engine.html`：编排引擎详细设计，包含状态规则引擎架构图、YAML 规则格式说明、LLM fallback 机制、Phase 0/1/2 流程图
- [x] 8.5 创建 `docs/design/skill-contracts.html`：Skill 合约体系详细设计，包含合约校验流程图、PRP 模板结构、Generator Pre-flight 检查流程、验收标准格式规范
- [x] 8.6 创建 `docs/design/evaluator-pipeline.html`：验收流水线详细设计，包含 Layer A/B/C 流程图、T1-T4 前端验收 tier、确定性检测增强、报告格式
- [x] 8.7 创建 `docs/design/knowledge-system.html`：知识积累体系详细设计，包含 patrol 摘要格式、progress.log 结构、known-issues.md 维护流程
- [x] 8.8 在 CLAUDE.md 中增加文档同步原则：修改 engine/、skills/、scripts/、rules/ 时需检查并更新 docs/design/ 对应页面

## 9. 验证与收尾

- [x] 9.1 在测试 repo 上运行完整 patrol 流程，验证 Python orchestrator + 合约校验 + 摘要归档
- [x] 9.2 运行全量单元测试：`python3 -m pytest tests/ -v`，确认覆盖率 >= 80%
- [x] 9.3 归档 `docs/harness-retrospective.html`（复盘文档），在 index.html 中链接作为历史参考
