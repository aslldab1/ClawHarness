# ClawHarness 集成测试设计

**日期**：2026-04-05  
**范围**：ClawHarness 完整链路集成测试，覆盖 OpenClaw cron 触发 → tmux session 投递 → harness patrol 执行 → GitHub issue 状态推进的全链路验证。

---

## Step 0：背景知识沉淀（集成测试前置步骤）

在执行集成测试之前，需将项目设计背景从 Claw-Coach brainstorm 文档中提炼并固化到 ClawHarness 项目下，确保后续任何 Claude 会话都能理解架构决策的来龙去脉。

**来源文档**（共 8 份，位于 `Claw-Coach/.superpowers/brainstorm/95995-1775360682/content/`）：

| 文件 | 内容 |
|------|------|
| `approaches.html` | 三种架构方案对比（Pipeline / 事件驱动 / OpenClaw 中心），最终选型 C 的原因 |
| `design-1-architecture.html` | 状态机设计、7 个 label 状态、Workflow 与事件映射、多 Agent 独立进程架构 |
| `design-2-routing-validator.html` | Claude vs Codex 分流规则、L1/L2/L3 三层验收管线、自动修复循环 |
| `design-2b-validator-rules.html` | 规则引擎设计、3 种规则类型（command/grep/llm）、3 种严重性、规则扩展流程 |
| `design-3-structure.html` | 框架 vs 消费方分离、三层文档保障、通知链路设计 |
| `design-4-integration.html` | 原始 webhook 驱动方案（5 个参与者的交互链路） |
| `design-4b-resilience.html` | 容错升级：轮询优先 + webhook 加速、并发锁、检查点断点续跑 |
| `design-5-openclaw-centric.html` | 最终采用的 OpenClaw 中心化架构，OpenClaw 作为唯一调度中心 |

**产出文档**：`docs/background/design-decisions.md`（已创建）

**验证点**：新 Claude 会话阅读 `design-decisions.md` 后，应能回答：
- 为什么选 OpenClaw 中心化而非 GitHub Actions webhook 驱动？
- `progress.json` 与 GitHub label 不一致时以哪个为准？
- 什么类型的 subtask 分配给 Claude vs Codex？
- 规则引擎如何扩展新规则？

---

## 背景与问题

现有 109 个测试全部是 mock-based 单元测试，测试内部逻辑分支，不验证任何真实外部依赖。真实链路上存在以下已知问题：

| 问题 | 现状 | 影响 |
|------|------|------|
| `harness` 不在 PATH | 安装于 `~/Library/Python/3.9/bin/`，不在系统 PATH | cron 运行报 `command not found` |
| `work_dir` 错误 | coder 以 `.harness/issues/<n>/` 为 cwd | subtask 无法读写项目代码 |
| delivery channel 未指定 | `"channel": "last"` + 多 channel 配置 → 报错 | cron 运行后无法通知 |
| sessionTarget 错误 | `"isolated"` + Codex model，非 Claude | 无法执行 harness CLI |
| cron message 过简 | 只有一行命令，无工作目录上下文 | Claude 不知道项目位置 |

---

## 架构目标

```
OpenClaw cron (every 5min)
    │
    ▼
patrol-dispatch.sh
    │ tmux has-session harness-patrol?
    ├─ yes → tmux send-keys (patrol message)
    └─ no  → tmux new-session → start claude → send-keys
                │
                ▼
        Claude Code (harness-patrol session)
                │  Bash tool
                ▼
        harness patrol --config .harness/config.yaml
                │
                ├─ list_harness_issues (gh CLI)
                │
                └─ for each issue:
                    ├─ harness:new        → invoke_planner → harness:planning → harness:plan-review
                    ├─ harness:implementing → invoke_coder (per subtask) → harness:validating
                    └─ harness:validating  → run_validation → harness:human-review / retry
```

---

## Section 1：基础设施修复（前置条件）

### Fix 1：harness PATH
`install.sh` 创建符号链接：
```bash
ln -sf ~/Library/Python/3.9/bin/harness /usr/local/bin/harness
```

### Fix 2：work_dir（coder 工作目录）
- `harness init` 时记录 `project_dir` 到 config.yaml
- `_handle_implement` 改为 `work_dir=Path(config["project_dir"])`
- issue_dir 仅用于存 plan.json / progress.json 等状态文件
- OpenClaw cron message 同步补充工作目录说明，让 Claude 有完整上下文

config.yaml 新增字段示例：
```yaml
project_dir: /Users/lin/workspace/AI/git/Claw-Coach
```

cron message 示例：
```
项目目录：/Users/lin/workspace/AI/git/Claw-Coach
执行巡检：harness patrol --config /Users/lin/workspace/AI/git/Claw-Coach/.harness/config.yaml
完成后输出执行摘要（处理了哪些 issue，每个 issue 的 action 和结果）。
```

### Fix 3：delivery channel
OpenClaw cron job 配置：
```json
"delivery": { "mode": "announce", "channel": "feishu" }
```

### Fix 4：SessionTarget → tmux-first（C 方案）
OpenClaw cron 改为调用 `scripts/patrol-dispatch.sh`，脚本实现 tmux-first 逻辑（见 Section 4）。

---

## Section 2：集成测试执行流程

### Phase 1：手动触发验证（先跑通基础链路）

不走 cron，直接命令行触发，验证 harness → gh → planner/coder 链路：

```
Step 1  Pre-flight checks（脚本自动执行）
        ✓ harness --help 可执行
        ✓ gh auth status 已认证
        ✓ claude --version 可用
        ✓ 拉取所有 harness issue，打印基线快照

Step 2  直接触发 patrol
        harness patrol --config <config_path>
        期望输出：[patrol] Scanning <repo> for harness issues...
                  [patrol] Found N issue(s)
                  [patrol] Dispatching #<n> (label=<label>)

Step 3  等待本轮 patrol 完成
        轮询所有 issue 的 progress.json，记录本轮状态变化

Step 4  验证产出
        Layer 2：.harness/logs/patrol-<ts>.jsonl 存在
        Layer 3：gh 验证 label 推进 + comment 新增
```

### Phase 2：OpenClaw cron 端到端验证

```
Step 1  确认 patrol-dispatch.sh 逻辑正确（单独测试脚本）
Step 2  手动触发一次 cron（openclaw cron trigger <job-id>）
Step 3  查看 ~/.openclaw/cron/runs/<job-id>.jsonl 最新记录
        期望：status=success，summary 包含 issue 处理摘要
Step 4  Layer 4：tmux snapshot diff 验证 Claude 实际执行内容
Step 5  对比 Phase 1 产出，确认行为一致
Step 6  输出集成测试报告
```

### 多轮执行说明

复杂任务（如 issue #86 含 13 个 subtask）不期望单轮完成：
- 每轮 patrol 推进尽可能多的 subtask，耗时 subtask 可能跨轮
- `progress.json` 是断点续跑的唯一依据，每轮幂等
- integration test 脚本追踪多轮状态变化，汇总到最终报告
- 报告按 issue 维度呈现，不限定具体 issue 编号

### 动态 Issue 处理

集成测试不写死任何 issue 编号，全程通过 `gh issue list` 动态拉取：
- Pre-flight：拉取所有 harness issue，记录基线状态
- 每轮 patrol 后：重新拉取，对比 label/comment 变化
- 测试报告：按 issue 维度汇总，覆盖当时存在的所有 harness issue

---

## Section 3：可观测性设计

### Layer 1：OpenClaw 层
```bash
# 查看最近一次 cron 运行结果
tail -1 ~/.openclaw/cron/runs/<job-id>.jsonl | python3 -m json.tool
```

### Layer 2：Harness 结构化日志
patrol 执行过程写入 `.harness/logs/patrol-<timestamp>.jsonl`：
```json
// 每个 issue dispatch 一条
{"ts": "...", "issue": 86, "label": "harness:implementing", "action": "implement", "result": "ok", "duration_ms": 12000}
// 每个 subtask invoke 一条
{"ts": "...", "issue": 86, "subtask_id": "T1", "executor": "claude", "exit_code": 0, "output_preview": "..."}
```

错误时记录完整 output（不截断为 500 字符），便于 debug。

### Layer 3：GitHub 验证脚本
```bash
# scripts/check-integration.sh
# 动态拉取所有 harness issue，输出状态矩阵
gh issue list --repo <repo> --json number,title,labels,comments \
  | python3 scripts/parse-harness-status.py
```

输出格式：
```
Issue  Label                   Comments  Last Action
#86    harness:validating       7         T6 complete, T7~T10 pending
```

### Layer 4：tmux 实时观测
```bash
# 查看 Claude 当前执行内容（不干扰）
tmux capture-pane -t harness-patrol -p | tail -50

# 查看完整执行历史
tmux capture-pane -t harness-patrol -p -S -3000 | less

# patrol-dispatch.sh 内置快照
# 派发前：.harness/logs/tmux-before-<ts>.txt
# 派发后 30s：.harness/logs/tmux-after-<ts>.txt
# diff 即为本次 cron 触发后 Claude 实际执行内容
```

验证点：
- 派发消息内容包含 project_dir + config path
- Claude 调用了 Bash tool 执行 `harness patrol`
- subtask prompt 内容与 plan.json 一致
- 执行完毕后 session 回到 idle（不阻塞下次 cron）

---

## Section 4：自动化脚本设计

### scripts/patrol-dispatch.sh

```bash
#!/usr/bin/env bash
set -euo pipefail

SESSION="harness-patrol"
PROJECT_DIR="/Users/lin/workspace/AI/git/Claw-Coach"
CONFIG="$PROJECT_DIR/.harness/config.yaml"
LOG_DIR="$PROJECT_DIR/.harness/logs"
mkdir -p "$LOG_DIR"

TS=$(date +%s)

# Layer 4：派发前快照
tmux capture-pane -t "$SESSION" -p -S -500 > "$LOG_DIR/tmux-before-$TS.txt" 2>/dev/null || true

# tmux-first：存在则复用，否则创建
if tmux has-session -t "$SESSION" 2>/dev/null; then
  echo "[dispatch] Reusing session $SESSION"
else
  echo "[dispatch] Session not found, creating..."
  tmux new-session -d -s "$SESSION" -c "$PROJECT_DIR"
  sleep 2
  tmux send-keys -t "$SESSION" "claude" Enter
  sleep 5
fi

# 发送巡检消息
MSG="项目目录：$PROJECT_DIR\n执行巡检：harness patrol --config $CONFIG\n完成后输出执行摘要。"
tmux send-keys -t "$SESSION" "$MSG" Enter

# Layer 4：30s 后快照
sleep 30
tmux capture-pane -t "$SESSION" -p -S -500 > "$LOG_DIR/tmux-after-$TS.txt" 2>/dev/null || true

echo "[dispatch] Snapshots saved: tmux-before-$TS.txt, tmux-after-$TS.txt"
```

### scripts/run-integration-test.sh

```bash
#!/usr/bin/env bash
# 集成测试入口脚本

REPORT_FILE=".harness/logs/integration-test-$(date +%Y%m%d-%H%M%S).md"

echo "# ClawHarness Integration Test Report" > "$REPORT_FILE"
echo "Date: $(date)" >> "$REPORT_FILE"

# Step 1：Pre-flight checks
check_preflight() {
  harness --help > /dev/null 2>&1   || fail "harness not on PATH"
  gh auth status > /dev/null 2>&1   || fail "gh not authenticated"
  claude --version > /dev/null 2>&1 || fail "claude CLI not found"
  echo "PASS pre-flight checks"
}

# Step 2：拉取所有 harness issue，记录基线
capture_issue_baseline() {
  gh issue list --repo "$(config_repo)" \
    --json number,title,labels \
    --limit 50 > .harness/logs/issues-baseline-$(date +%s).json
  echo "Baseline captured: $(cat .harness/logs/issues-baseline-*.json | python3 -c 'import json,sys; d=json.load(sys.stdin); print(len(d), "issues")')"
}

# Step 3：手动触发 patrol
run_patrol() {
  harness patrol --config "$CONFIG_PATH" 2>&1 | tee -a "$REPORT_FILE"
}

# Step 4：轮询进度（最多等 30 分钟，每 60s 检查一次）
wait_for_progress() {
  for i in $(seq 1 30); do
    sleep 60
    NEW_SNAPSHOT=$(gh issue list --repo "$(config_repo)" --json number,labels --limit 50)
    echo "Round $i: $NEW_SNAPSHOT" >> "$REPORT_FILE"
    # 若所有 issue 到达 human-review 或 done 则提前退出
  done
}

# Step 5：最终 Layer 3 验证
verify_github_state() {
  bash scripts/check-integration.sh >> "$REPORT_FILE"
}

# Step 6：输出报告（不自动 enable cron）
echo ""
echo "Integration test complete. Report: $REPORT_FILE"
echo "To enable cron: openclaw cron update <job-id> --enable"
```

### OpenClaw cron job 最终配置

```json
{
  "name": "harness-patrol-claw-coach",
  "enabled": false,
  "schedule": { "kind": "every", "everyMs": 300000 },
  "sessionTarget": "existing-tmux-or-create",
  "payload": {
    "kind": "shell",
    "command": "bash /Users/lin/workspace/AI/git/ClawHarness/scripts/patrol-dispatch.sh"
  },
  "delivery": { "mode": "announce", "channel": "feishu" }
}
```

---

## 验收矩阵（issue #86 示例，动态适用于所有 harness issue）

| Subtask | Executor | 期望产出 | 验证层 |
|---------|----------|---------|-------|
| T1 | claude | Stitch Project + Design System 创建 | Layer 3 comment |
| T2~T5 | claude | 4 个页面 Screen ID | Layer 3 comment |
| T6 | claude | `docs/machine/contracts/ui-design-spec.md` | Layer 2 log + 文件检查 |
| T7~T10 | codex | `src/ui/pages/*.py` 可 import | Layer 2 log + python3 import |
| T11 | codex | pytest exit 0 | Layer 2 log |
| T12 | codex | playwright pass | Layer 2 log |
| T13 | claude | `l3-acceptance-report.md` 存在 | Layer 2 log + 文件检查 |
| 全部 | — | label → `harness:human-review` | Layer 3 gh label |

---

## 不在范围内

- 自动 enable cron（需人工决定）
- Feishu 通知内容格式验证
- Codex fallback 路径（codex → claude）的单独集成测试
