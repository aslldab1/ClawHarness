# ClawHarness — Claude 必读

## 项目定位

ClawHarness 是一个独立的自动化开发流程框架。OpenClaw 做调度中心，GitHub Actions 做 CI/E2E，Claude Code 和 Codex 做实现。

## 架构核心

- **状态机**: Issue label 驱动，7 个状态 (new → planning → plan-review → implementing → validating → human-review → done + blocked)
- **调度**: OpenClaw cron 每 5 分钟轮询，幂等 dispatch
- **执行**: Claude Code (高风险/架构) + Codex (低风险/批量)
- **验收**: L1-CI + L2-E2E + L3-LLM 三层管线
- **容错**: progress.json 检查点 + lock 机制 + 心跳 + 断点续跑

## 目录结构

| 目录 | 职责 |
|------|------|
| `engine/` | 核心引擎：状态机、规则引擎、路由、执行器、通知 |
| `rules/` | 内置通用验收规则 (YAML) |
| `prompts/` | Agent 角色 prompt 模板 |
| `skills/` | OpenClaw Skill 定义 |
| `tests/` | 单元测试 |
| `docs/` | 文档 |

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

详见 `docs/RULES.md`。

## 开发原则

1. **所有 engine/ 代码必须有对应测试** — 覆盖率 >= 80%
2. **GitHub Issue 是唯一的状态 source of truth** — label + issue comment 中的 harness meta 驱动状态机
3. **规则不硬编码** — 所有验收逻辑通过 YAML 规则文件定义
4. **幂等性** — Orchestration 同一状态重复调用不会产生副作用
5. **修改 OpenClaw 配置前必须与用户确认** — 包括但不限于 cron 调度、skill 定义、dispatch 规则、OpenClaw 服务配置等任何涉及 OpenClaw 的变更，必须先向用户说明变更内容和原因，得到明确确认后再执行
6. **每次更新代码后必须执行 /everything-claude-code:update-docs** — 确保文档与代码保持同步
7. **设计文档使用 HTML 格式** — 通过 Canvas 画图确保可读性，存放在 `docs/` 目录下

## 命令

```bash
# 运行测试
python3 -m pytest tests/ -v

# 运行 lint
ruff check engine/ tests/

# 加载并验证规则
python3 -c "from engine.rule_loader import load_rules; print(load_rules('rules/'))"
```

## CLI 命令

```bash
# 初始化项目
harness init --repo owner/repo --project-dir .

# 巡检一轮（cron 调用）
harness patrol --config .harness/config.yaml

# 手动验证
harness validate --rules-dirs rules/,.harness/rules/
```
