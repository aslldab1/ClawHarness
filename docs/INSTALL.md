# ClawHarness 安装手册

## 概览

ClawHarness 是一个自动化开发流程框架，通过 OpenClaw 调度 Claude Code/Codex 实现：

**人工提需求 → AI 拆解方案 → 人工审批 → AI 实现 → 自动验收 → 人工确认 → 合并**

## 前置条件

| 依赖 | 版本 | 用途 | 安装 |
|------|------|------|------|
| Python | 3.11+ | 引擎运行 | `brew install python@3.11` |
| gh CLI | 2.x | GitHub API | `brew install gh` |
| OpenClaw | latest | 调度中心 | 参考 OpenClaw 文档 |
| Claude Code | latest | AI 执行器 | `npm install -g @anthropic/claude-code` |
| Codex (可选) | latest | 批量执行器 | `npm install -g @openai/codex` |

## 安装步骤

### 1. 克隆 ClawHarness

```bash
git clone https://github.com/aslldab1/ClawHarness.git
cd ClawHarness
pip install -e ".[dev]"
```

### 2. 初始化目标项目

```bash
# 在目标项目根目录执行
harness init --repo owner/repo-name --project-dir .
```

这会：
- 创建 `.harness/` 目录（config.yaml, rules/, issues/）
- 复制 `harness-ci.yml` 到 `.github/workflows/`
- 创建 8 个 GitHub labels（harness:new ~ harness:done）
- 添加 `.harness/issues/` 到 `.gitignore`

### 3. 配置 `.harness/config.yaml`

```yaml
repo: "owner/repo-name"
label_prefix: "harness:"

planner:
  model: "claude-sonnet-4-20250514"

coder:
  model: "claude-sonnet-4-20250514"
  codex_enabled: true

validator:
  rule_layers: [L1, L2, L3]

notify:
  provider: "feishu"         # github | feishu
```

### 4. 注册 OpenClaw Cron

```bash
# 安装 Skill 到 OpenClaw
cp -r /path/to/ClawHarness/skills/harness-dispatcher ~/.openclaw/workspace/skills/

# 注册定时巡检
openclaw cron add \
  --name "harness-patrol" \
  --cron "*/5 * * * *" \
  --tz "Asia/Shanghai" \
  --message "harness patrol --config /path/to/project/.harness/config.yaml"

# 验证
openclaw cron list
```

### 5. 验证安装

```bash
# 检查 CLI
harness --help

# 手动运行一轮巡检
harness patrol --config .harness/config.yaml

# 手动运行验证
harness validate --rules-dirs rules/ --diff ""
```

## 使用流程

### 创建需求

1. 在 GitHub 创建 Issue，描述需求和验收标准
2. 添加 label `harness:new`
3. 等待 ≤5 分钟，OpenClaw cron 自动发现并开始处理

### 审批方案

方案生成后，你会收到通知（GitHub comment 或飞书消息）：

- **GitHub**: 在 Issue 评论区看到方案 → 手动切 label 为 `harness:implementing`
- **飞书**: 收到方案通知 → 回复 `approve` / `reject 原因`

### 验收交付

验收通过后：

- **GitHub**: Review PR → Approve → 自动合并
- **飞书**: 收到通知 → 回复 `approve`

### 阻塞处理

收到 blocked 通知时：
1. 查看 Issue 评论了解原因
2. 回复澄清或手动修复
3. 切 label 回 `harness:implementing` 或 `harness:validating` 恢复

## 添加项目专属规则

```bash
# 复制模板
cp rules/_template.yaml .harness/rules/L1-ci/my-rule.yaml

# 编辑规则
vim .harness/rules/L1-ci/my-rule.yaml

# Commit 即生效
git add .harness/rules/ && git commit -m "chore: add custom validation rule"
```

## 故障排查

| 问题 | 排查步骤 |
|------|---------|
| Cron 不执行 | `openclaw cron list` 确认注册；`openclaw log` 查看日志 |
| Label 不变 | 检查 `.harness/issues/<N>/progress.json` 的 phase 字段 |
| Planner 失败 | 检查 `claude` CLI 是否可用；查看 issues/<N>/ 下的错误日志 |
| 验证不通过 | `harness validate --rules-dirs rules/ --diff "$(git diff)"` 手动排查 |
| Lock 卡死 | 删除 progress.json 的 `locked_by` 字段，或等 15 分钟自动释放 |

## 命令速查

| 命令 | 用途 |
|------|------|
| `harness init --repo R` | 初始化项目 |
| `harness patrol --config C` | 运行一轮巡检 |
| `harness validate --rules-dirs D` | 手动验证 |
| `openclaw cron add ...` | 注册定时任务 |
| `openclaw cron list` | 查看定时任务 |
| `openclaw cron remove --name N` | 移除定时任务 |
