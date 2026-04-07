# ClawHarness 架构文档

> 本文档是 ClawHarness 的完整技术参考，覆盖系统架构、参与者职责、Session 设计、执行流程、状态机、容错机制和已知问题。
> 背景设计决策见 `docs/background/design-decisions.md`。

---

## 一、系统全景

ClawHarness 是一个自动化开发流程框架，把 GitHub Issue 从提出到合并的全链路自动化。

### 参与者与职责

```
┌─────────────────────────────────────────────────────────────────┐
│  OpenClaw                                                        │
│  唯一调度中心 · 定时触发 · 消息路由 · 飞书通知                      │
│  不做任何 GitHub 操作，不做任何状态判断                              │
└──────────────────────────┬──────────────────────────────────────┘
                           │ 每 5 分钟，发消息到 tmux session
                           ▼
┌─────────────────────────────────────────────────────────────────┐
│  第一层 Claude（tmux 持久会话 harness-patrol）                     │
│  接收 OpenClaw 消息 → 执行 harness patrol 命令                    │
│  读取 config.yaml → 拉取 GitHub issues → 逐个 dispatch           │
└──────┬─────────────────────────────────────────────────────────┘
       │ subprocess: claude -p <prompt>（每个 subtask 独立进程）
       ▼
┌──────────────────────────┐   ┌──────────────────────────────────┐
│  第二层 Claude Planner    │   │  第二层 Claude/Codex Coder        │
│  读 issue → 拆 subtask   │   │  读 subtask → 实现代码            │
│  输出 plan.json          │   │  TDD → commit → exit              │
│  一次性进程，用完即毁      │   │  一次性进程，用完即毁              │
└──────────────────────────┘   └──────────────────────────────────┘
       │
       ▼
┌──────────────────────────┐
│  GitHub Actions           │
│  CI (L1) · E2E (L2)      │
│  保留，不由 ClawHarness 管 │
└──────────────────────────┘
```

**关键原则：Claude/Codex/Actions 都是无状态执行器，被调用时干活，干完就退出。OpenClaw 是唯一有状态的调度中心。**

---

## 二、Session 架构

### Session 1：tmux 持久会话（patrol 入口）

| 项目 | 说明 |
|------|------|
| session 名称 | `harness-patrol` |
| 生命周期 | 持久，等待下次 cron 触发 |
| 上下文 | 交互式，历史累积 |
| 职责 | 接收 OpenClaw 消息，运行 `harness patrol` |
| 创建方式 | `patrol-dispatch.sh` 自动创建（若不存在） |

**注意**：Session 1 的上下文会随每次 patrol 逐渐积累。多轮执行后可能产生上下文污染。
当前未处理这个问题，长期运行需关注。

### Session 2~N：`-p` 一次性子进程（planner/coder）

每个 planner 调用和每个 subtask coder 调用都是独立的 `claude -p` 子进程：

```python
subprocess.run(
    ["claude", "-p", "<prompt>", "--output-format", "text"],
    capture_output=True,   # 不交互，stdout 捕获到变量
    cwd=str(work_dir),
)
```

| 项目 | 说明 |
|------|------|
| 生命周期 | 用完即毁，任务完成后进程退出 |
| 上下文 | 只有当次 prompt，零历史记忆 |
| 隔离性 | 每次完全新鲜，issue 间互不影响 |
| 数量 | 每个 subtask 各 1 个，顺序串行 |
| Codex | 同样是 `codex --quiet --prompt` 子进程 |

### Session 数量示意（issue #86 为例）

```
cron 触发
  └─ [Session 1 持久] harness-patrol tmux
       ├─ [Session 2 一次性] claude -p "planner + issue #86"  → exit
       ├─ [Session 3 一次性] claude -p "coder + T1"          → exit
       ├─ [Session 4 一次性] claude -p "coder + T2"          → exit
       ├─ [Session 5 一次性] claude -p "coder + T3"          → exit
       │   ... 每个 subtask 各一个
       └─ [Session N 一次性] claude -p "coder + T13"         → exit
```

---

## 三、Claude 执行流程的定义方式

### 第一层 Claude：无 skill，裸消息

OpenClaw 发送纯文本消息给 tmux session：
```
项目目录：/Users/lin/workspace/AI/git/Claw-Coach
执行巡检：harness patrol --config /Users/lin/workspace/AI/git/Claw-Coach/.harness/config.yaml
完成后输出执行摘要。
```
第一层 Claude 靠通用能力识别这是 shell 命令并执行。**无结构化 prompt 或 skill 定义**（待改进）。

### 第二层 Claude Planner：`prompts/planner.md`

`invoke_planner()` 拼接 prompt：
```
prompts/planner.md 内容
+ CLAUDE.md 项目上下文
+ Issue #{n}: {title}\n{body}
+ JSON 输出 Schema
```
调用：`claude -p "<上述内容>" --output-format text`

Planner 输出结构化 JSON，harness 解析后写入 `plan.json`。

### 第二层 Claude Coder：`prompts/coder.md`

`invoke_coder()` 拼接 prompt：
```
prompts/coder.md 内容
+ Subtask Details:
  - ID: T1
  - Title: ...
  - Branch: harness/86
  - Description: ...
  - Acceptance Criteria: ...
```
调用：`claude -p "<上述内容>" --output-format text`，`cwd` 为项目根目录。

Coder 执行 TDD 流程（RED → GREEN → IMPROVE），完成后 exit 0。

### `skills/harness-dispatcher/SKILL.md`

这是**文档性 skill**，说明 `harness` 命令用法（patrol/init/validate），供 Claude 在会话中参考。
**当前未安装到 OpenClaw 作为可执行 skill。**

---

## 四、完整执行链路（以 issue #86 T1 为例）

```
① OpenClaw cron 触发（每 5 分钟）
   └─ 调用 scripts/patrol-dispatch.sh

② patrol-dispatch.sh
   ├─ tmux has-session harness-patrol?
   │    否 → tmux new-session -s harness-patrol -c /Claw-Coach
   │         → tmux send-keys "claude" Enter → 等 5s
   │    是 → 直接进入下一步
   ├─ 保存 tmux 快照 → .harness/logs/tmux-before-<ts>.txt
   └─ tmux send-keys: "项目目录...  harness patrol --config ..."

③ 第一层 Claude（Session 1）收到消息
   └─ Bash 工具执行: harness patrol --config .harness/config.yaml

④ harness patrol 脚本
   ├─ yaml.safe_load(config.yaml) → repo, project_dir, ...
   ├─ list_harness_issues(repo)   → gh issue list → [{#86, label: harness:implementing}]
   ├─ try_acquire_lock(issue_dir, run_id) → 写 progress.json.locked_by
   ├─ get_next_action("harness:implementing") → "implement"
   └─ dispatch_issue(#86) → _handle_implement()

⑤ _handle_implement()
   ├─ 加载 plan.json → 13 subtasks
   ├─ build_execution_order(subtasks) → [T1, T2, T3, T4, T5, T6, T7, ..., T13]（拓扑排序）
   ├─ 加载 progress.json → done_ids = {} （全未完成）
   └─ for subtask in ordered:
        if subtask.id in done_ids: continue
        executor = route_subtask(subtask)  → "claude" or "codex"
        coder_result = invoke_coder(subtask, work_dir=/Claw-Coach, branch="harness/86")
        progress.subtasks[T1].status = "done" / "error"
        progress_path.write(...)   ← 每步 checkpoint

⑥ invoke_coder(T1, executor="claude")
   ├─ 拼接 prompt: prompts/coder.md + T1 subtask 详情
   └─ subprocess: claude -p "<prompt>" --output-format text
                  cwd=/Claw-Coach

⑦ 第二层 Claude（Session 2，一次性）
   ├─ 读 T1 acceptance: "创建 Stitch Project + Design System"
   ├─ 调用 mcp__stitch__create_project(...)
   ├─ 调用 mcp__stitch__create_design_system(...)
   └─ 输出 "SUBTASK: T1\nSTATUS: DONE\n..." → exit 0

⑧ 回到 _handle_implement()
   ├─ T1 → done，继续 T2
   ├─ T2/T3/T4/T5 各自 invoke_coder（同上，各一个子进程）
   ├─ T6 → done → 继续 T7（T7 depends_on T6，现在可执行）
   └─ ... 直到 T13 完成或某个 subtask error

⑨ 全部完成后
   ├─ transition_label: implementing → validating
   ├─ post_comment(#86, 进度摘要)
   └─ send(notification) → feishu 通知

⑩ 下次 cron（5 分钟后）
   └─ _handle_validate() → run_validation(rules_dirs) → L1/L2/L3 规则
```

---

## 五、状态机

```
new ──→ planning ──→ plan-review ──→ implementing ──→ validating ──→ human-review ──→ done
                                          ↑               │ fail(retry)
                                          └───────────────┘
任何阶段均可 → blocked（需人工介入）
```

| Label | Dispatcher 动作 |
|-------|----------------|
| `harness:new` | 调用 planner |
| `harness:planning` | 调用 planner（续跑） |
| `harness:plan-review` | 等待，不做事 |
| `harness:implementing` | 调用 coder（逐 subtask） |
| `harness:validating` | 运行验收规则 |
| `harness:human-review` | 等待，不做事 |
| `harness:done` | 无动作 |
| `harness:blocked` | 等待，不做事 |

**`progress.json` 是唯一状态 source of truth。label 与之不一致时以 `progress.json` 为准。**

---

## 六、任务分流规则

| 分配给 Claude | 分配给 Codex |
|-------------|------------|
| 架构设计、新模块 | 已定义接口的实现 |
| LLM 调用链路 | 单元测试 / 集成测试 |
| 数据模型 / 接口契约变更 | UI 页面（设计稿已有） |
| 安全相关代码 | CRUD / 模板代码 |
| 核心算法 / 评分逻辑 | CI/CD 配置 |
| 跨模块 bug fix | 文档生成 |

路由逻辑在 `engine/router.py`：`risk=high` 或 `complexity=high` → claude；其余 → codex，codex 失败时 fallback 到 claude。

---

## 七、验收规则引擎（L1/L2/L3）

### 规则目录

```
rules/           ← 框架内置规则（随 ClawHarness 版本管理）
  L1/            ← CI 基础检查
  L2/            ← E2E 功能验证
  L3/            ← LLM 评审

.harness/rules/  ← 项目专属规则（不随框架升级覆盖）
```

### 规则类型

| 类型 | 机制 | 适用 |
|------|------|------|
| `command` | shell 命令 exit code | lint、test、build |
| `grep` | 正则匹配 diff/文件，命中则 FAIL | 禁止 hardcoded secrets |
| `llm` | prompt + context → LLM 判断 | 主观质量、架构一致性 |

### 严重性

| 级别 | 影响 |
|------|------|
| `required` | FAIL → 整体 FAIL，必须修复 |
| `recommended` | FAIL → 标 WARN，不阻塞 |
| `info` | 仅展示 |

添加规则 = 新建 YAML 文件，commit 后自动生效，无需改代码。

---

## 八、容错机制

| 机制 | 实现 |
|------|------|
| **幂等轮询** | cron 每 5 分钟扫描，重复调用无副作用 |
| **并发锁** | `progress.json.locked_by` + `locked_at`，15min 超时自动接管 |
| **检查点** | 每个 subtask 完成后立刻写入 progress.json，崩溃后续跑 |
| **心跳** | `heartbeat` 字段，检测 stale agent |
| **重试** | `attempt` / `max_attempts`（默认 3），超限 → `harness:blocked` |

---

## 九、目录结构

```
ClawHarness/
├── engine/              # 核心引擎
│   ├── models.py        # Pydantic 数据模型
│   ├── dispatcher.py    # 状态机 + lock 机制
│   ├── router.py        # Claude/Codex 分流
│   ├── planner_agent.py # Planner subprocess 调用
│   ├── coder_agent.py   # Coder subprocess 调用
│   ├── rule_loader.py   # YAML 规则加载
│   ├── rule_executor.py # 规则执行（command/grep/llm）
│   ├── validator.py     # L1/L2/L3 验收编排
│   └── notifier.py      # 通知（feishu/github）
├── cli/
│   ├── main.py          # CLI 入口（patrol/init/validate）
│   ├── patrol.py        # patrol 主逻辑（dispatch_issue）
│   ├── github_client.py # gh CLI 封装
│   └── init_project.py  # harness init
├── prompts/
│   ├── planner.md       # Planner agent 系统 prompt
│   └── coder.md         # Coder agent 系统 prompt
├── rules/               # 内置验收规则（YAML）
├── skills/
│   └── harness-dispatcher/SKILL.md  # 文档性 skill（未安装到 OpenClaw）
├── scripts/             # 待创建
│   ├── patrol-dispatch.sh           # tmux-first 调度脚本
│   ├── run-integration-test.sh      # 集成测试入口
│   └── check-integration.sh        # GitHub 状态验证
├── tests/
│   ├── unit/            # mock-based 单元测试（109 个）
│   └── integration/     # 集成测试（待完善）
└── docs/
    ├── ARCHITECTURE.md  # 本文档
    ├── RULES.md         # 规则引擎手册
    ├── SETUP.md         # 接入指南
    ├── background/
    │   └── design-decisions.md      # 架构选型背景
    └── superpowers/
        └── specs/
            └── 2026-04-05-integration-test-design.md  # 集成测试设计
```

---

## 十、已知问题（待修复）

| # | 问题 | 现状 | 影响 |
|---|------|------|------|
| 1 | `harness` 不在 PATH | 安装在 `~/Library/Python/3.9/bin/`，OpenClaw 环境找不到 | cron 报 `command not found` |
| 2 | `work_dir` 错误 | coder 的 `cwd` 指向 `.harness/issues/<n>/` | subtask 无法读写项目代码 |
| 3 | delivery channel 未指定 | `"channel": "last"` + feishu + dingtalk → 报错 | cron 通知失败 |
| 4 | sessionTarget 错误 | `isolated` + Codex model | 第一层用了 Codex，且无 harness PATH |
| 5 | cron message 过简 | 只有一行命令，无工作目录上下文 | Claude 不知道项目位置 |
| 6 | `patrol-dispatch.sh` 不存在 | 尚未创建 | tmux-first 逻辑无法执行 |
| 7 | 结构化日志缺失 | 只有 `print()`，无结构化输出 | 集成测试无法验证执行链路 |
| 8 | Session 1 上下文无限累积 | 每次 patrol 追加历史，长期不稳定 | 多轮运行后行为可能劣化 |
| 9 | `planner.md` schema 与代码不一致 | prompt 输出 `issue_number`/`route_to`，代码期望 `issue`/`executor` | 依赖代码里的字段名修复逻辑 |

---

## 十一、集成测试方案

详见 `docs/superpowers/specs/2026-04-05-integration-test-design.md`。

简要流程：
1. **Pre-flight**：验证 harness/gh/claude 可执行，拉取所有 harness issue 基线
2. **Phase 1**：手动触发 patrol，观察 Layer 2（日志）+ Layer 3（gh 状态）+ Layer 4（tmux 快照）
3. **Phase 2**：通过 OpenClaw cron 触发，验证端到端链路（含飞书通知）
4. **多轮**：复杂任务跨多轮 cron 执行，报告按 issue 维度汇总
5. **报告**：输出 `.harness/logs/integration-test-<ts>.md`，不自动 enable cron

---

## 十二、OpenClaw cron job 配置（目标状态）

```json
{
  "id": "63769c83-a65e-44d9-8abf-b1a8aea17c8b",
  "name": "harness-patrol-claw-coach",
  "enabled": false,
  "schedule": { "kind": "every", "everyMs": 300000 },
  "payload": {
    "kind": "shell",
    "command": "bash /Users/lin/workspace/AI/git/ClawHarness/scripts/patrol-dispatch.sh"
  },
  "delivery": { "mode": "announce", "channel": "feishu" }
}
```

`patrol-dispatch.sh` 实现 tmux-first 逻辑：
1. `tmux has-session harness-patrol` → 存在则复用，否则新建 + 启动 claude
2. 保存 before 快照
3. `tmux send-keys` 发送 patrol 消息（含工作目录说明）
4. 30s 后保存 after 快照
