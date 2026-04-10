# ClawHarness — Claude 必读

## 项目定位

ClawHarness 是一个 Claude Code 插件，自动化 GitHub Issue 到 PR 的完整流水线。OpenClaw 做调度中心，GitHub Actions 做 CI/E2E，Claude Code 做实现。

## 架构核心

- **状态机**: Issue label 驱动，7 个状态 (new → planning → plan-review → implementing → validating → human-review → done + blocked)
- **调度**: OpenClaw cron 每 5 分钟触发 patrol.sh，两阶段派发
- **执行**: 4 个独立 Skill（orchestration、planner、generator、evaluator），每个运行在独立 `claude -p` 会话
- **验收**: Layer A（项目级 YAML 规则）+ Layer B（任务级验收标准）
- **容错**: flock 文件锁防重复 + 状态修复机制 + 30 分钟超时检测 + 分层重试
- **防重复**: patrol.sh 使用 flock 确保同一 work-dir 只有一个实例；每个 Skill 第一步切换 label 缩小竞态窗口

## 目录结构

| 目录 | 职责 |
|------|------|
| `.claude-plugin/` | 插件清单 |
| `skills/` | 4 个 Skill 定义（orchestration、planner、generator、evaluator） |
| `scripts/` | patrol.sh 入口脚本 |
| `config/` | 运行时配置（Orchestration CLAUDE.md 等），patrol.sh 自动 copy 到 work-dir |
| `engine/` | Python 工具库（github_client、models、rule_loader、rule_executor、validator） |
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
9. **严禁在人工审核前 merge 到 main 分支** — 必须保持 main 干净，违反即视为流程破坏
   - Evaluator 验收通过后**只能**：push 分支到远程 + 创建 **Draft PR** + 保持前端服务运行 + 切 label 到 `harness:human-review`
   - Evaluator **严禁**：`gh pr merge`、`git merge`、`--auto`、`--squash --auto`、`git worktree remove`、`git push origin --delete`、`git branch -D`、kill 前端服务
   - Merge 只能由 Orchestration 在检测到人工审核通过（人工在 issue 上的非 bot 评论）后，将 label 切到 `harness:done` 时触发；此时才统一清理 worktree、分支、前端服务
   - 前端改造的 worktree 必须保留到人工审核完成，人工要在该 worktree 下起的服务上访问页面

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
