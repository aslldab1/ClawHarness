# ClawHarness — Claude 必读

## 项目定位

ClawHarness 是一个 Claude Code 插件，自动化 GitHub Issue 到 PR 的完整流水线。OpenClaw 做调度中心，GitHub Actions 做 CI/E2E，Claude Code 做实现。

## 架构核心

- **状态机**: Issue label 驱动，7 个状态 (new → planning → plan-review → implementing → validating → human-review → done + blocked)
- **调度**: OpenClaw cron 每 5 分钟触发 patrol.sh，两阶段派发
- **执行**: 4 个独立 Skill（orchestration、planner、generator、evaluator），每个运行在独立 `claude -p` 会话
- **验收**: Layer A（项目级 YAML 规则）+ Layer B（任务级验收标准）+ Layer C（整体验收标准）+ T1-T4 前端验收
- **容错**: flock 文件锁防重复 + 状态修复机制 + 30 分钟超时检测 + 分层重试
- **防重复**: patrol.sh 使用 flock 确保同一 work-dir 只有一个实例；每个 Skill 第一步切换 label 缩小竞态窗口

## 目录结构

| 目录 | 职责 |
|------|------|
| `.claude-plugin/` | 插件清单 |
| `skills/` | 4 个 Skill 定义（orchestration、planner、generator、evaluator） |
| `scripts/` | patrol.sh 入口脚本 |
| `config/` | 运行时配置（Orchestration CLAUDE.md 等），patrol.sh 自动 copy 到 work-dir |
| `engine/` | Python 工具库（github_client、models、rule_loader、rule_executor、validator、state_engine、contract_validator、orchestrator） |
| `rules/` | 验收规则 YAML（L1/L2/L3） |
| `tests/` | 单元测试 |
| `docs/` | 设计文档（HTML） |

## 规则扩展规范

验收规则是 YAML 文件，存放在 `rules/` 目录下按层级组织。

**添加新规则**: 复制 `rules/_template.yaml` → 填写字段 → 放入对应层级目录 → commit 即生效。

**三种规则类型**:
- `command`: 执行 shell 命令，exit code 判断 PASS/FAIL
- `grep`: 正则匹配 diff/文件内容，命中即 FAIL
- `llm`: 发给 LLM 评审，LLM 判断 PASS/FAIL

**三种严重性**:
- `required`: FAIL 则整体 FAIL，必须修复
- `recommended`: FAIL 不阻塞，报告标 WARN
- `info`: 仅展示，不影响结论

## 开发原则

1. **所有 engine/ 代码必须有对应测试** — 覆盖率 >= 80%
2. **GitHub Issue 是唯一的状态 source of truth** — label、comment、子 issue
3. **规则不硬编码** — 所有验收逻辑通过 YAML 规则文件定义
4. **幂等性** — 相同状态 + 相同输入 = 相同决策
5. **修改 OpenClaw 配置前必须与用户确认**
6. **每次更新代码后必须执行 /everything-claude-code:update-docs** — 这是强制步骤，直接执行，不需要跟用户确认
7. **设计文档使用 HTML 格式** — 通过 Canvas 画图确保可读性
8. **方案设计讨论使用交互式 HTML 文档** — 表格展示问题/影响面/建议方案，每行有勾选框和评论输入框供人工反馈，页面底部有"生成反馈 Prompt"按钮一键产出最终行动指令。生成后在浏览器打开供人工操作
10. **HTML 文档中禁止使用 ASCII 画图** — 所有架构图、状态机图、流程图必须使用 Canvas（HTML5 Canvas API）绘制，ASCII 图难以阅读且不美观
9. **严禁在人工审核前 merge 到 main 分支** — 必须保持 main 干净，违反即视为流程破坏
   - Evaluator 验收通过后**只能**：push 分支到远程 + 创建 **Draft PR** + 保持前端服务运行 + 切 label 到 `harness:human-review`
   - Evaluator **严禁**：`gh pr merge`、`git merge`、`--auto`、`--squash --auto`、`git worktree remove`、`git push origin --delete`、`git branch -D`、kill 前端服务
   - Merge 只能由 Orchestration 在检测到人工审核通过（人工在 issue 上的非 bot 评论）后，将 label 切到 `harness:done` 时触发；此时才统一清理 worktree、分支、前端服务
   - 前端改造的 worktree 必须保留到人工审核完成，人工要在该 worktree 下起的服务上访问页面
11. **迭代 harness Skill 前必须先阅读 docs/known-issues.md** — 了解目标模块的已知问题，避免重复踩坑

## 工作模式

本项目处于长期能力建设的开发调试阶段。核心工作模式是：

1. **轮询式 patrol 执行** — 通过 patrol-20rounds.sh 批量运行 patrol 轮次，观察 harness 的端到端行为
2. **问题发现与记录** — 每轮 patrol 完成后，必须回顾该轮的 orchestration/dispatch/skill 日志，识别新问题
3. **持续维护 known-issues.md（目录+详情两层结构）**：
   - `docs/known-issues.md` 是**索引文件**，每条问题用列表项描述，100 字以内涵盖：时间、问题影响、解决状态、解决方案，末尾附 `→ [现场复盘](issues/ISS-NNN.md)` 链接
   - `docs/issues/ISS-NNN.md` 是**详细复盘文件**，包含完整现场日志、根因分析、修复 diff、回归测试、教训总结
   - 发现新问题时：先在 known-issues.md 追加索引条目，再创建对应的详情文件
4. **修复+回归测试** — 每个问题修复时必须补充对应的单元测试（`tests/`），防止回归
5. **progress.log 自动追踪** — patrol.sh 每轮结束自动 append 摘要到 `workspace/progress.log`，dispatch 队列归档到 `workspace/archive/`

> 这个工作循环是：**跑 patrol → 发现问题 → 记录 known-issues → 修复+测试 → 再跑 patrol**，持续迭代。

## 设计原则

### 确定性优先
能用确定性代码（Python/Shell/exit code）实现的逻辑，不要用 LLM 判断。LLM 只用于真正需要判断力的场景（代码实现、质量评审、自然语言理解）。每新增一个 LLM 判断步骤，必须同时考虑：该步骤失败时的确定性 fallback 是什么？

### 幂等性
相同状态 + 相同输入 = 相同决策。Skill 不依赖隐含状态。

### 生命周期统一
所有状态转换由 Orchestration 统一处理。Generator 只关闭子 issue，Evaluator 只写验收报告和 harness:meta。任何 Skill 不越权修改父 issue label。

## Skill 修改规范

修改任何 Skill 文件（skills/*/SKILL.md）时：

1. **影响评估**: 确认该 Skill 的下游消费者（谁读它的输出？谁依赖它的 label 变更？）
2. **先读 known-issues.md**: 查阅目标模块的已知问题
3. **最小变更**: 只改必要部分，不重构无关逻辑
4. **向后兼容**: 新增字段可选，不删除现有字段
5. **测试验证**: 修改 engine/ 代码后运行 `python3 -m pytest tests/ -v`
6. **文档同步**: 更新 docs/known-issues.md 中相关条目

## 文档同步

修改 `engine/`、`skills/`、`scripts/`、`rules/` 时需检查并更新 `docs/design/` 对应页面，确保设计文档与代码实现保持一致。

## 命令

```bash
# 运行测试
python3 -m pytest tests/ -v

# 运行 lint
ruff check engine/ tests/

# 加载并验证规则
python3 -c "from engine.rule_loader import load_rules; print(load_rules('rules/'))"

# 运行 patrol（OpenClaw 调用）
scripts/patrol.sh --repo owner/repo --project-dir /path/to/project --work-dir /tmp/harness/project
```
