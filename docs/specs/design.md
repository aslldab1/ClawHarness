# Project Harness 设计规格

> **状态**: Draft — 待用户 Review  
> **日期**: 2026-04-05  
> **作者**: Claude + lin  
> **参考**: [Anthropic Harness Design for Long-Running Apps](https://www.anthropic.com/engineering/harness-design-long-running-apps)

---

## 1. 产品定位

Project Harness 是一个**独立的自动化开发流程框架**，实现：

**人工提交需求 → AI 拆解方案 → 人工审批 → AI 实现 → 自动验收 → 人工最终确认 → 合并交付**

核心价值：将大规模需求拆解为可追踪的子任务，由 Claude Code 和 Codex 协同实现，通过三层自动验收减少人工 review 负担，最终交付人工验收。

### 设计原则

1. **OpenClaw 是唯一的调度中心** — 轮询、决策、分发、监控、通知全由它负责
2. **Claude / Codex / GitHub Actions 都是无状态执行器** — 被调用时干活，干完就退出
3. **轮询优先** — cron 每 5 分钟巡检，webhook 丢失最多延迟 5 分钟
4. **检查点断点续跑** — 每个子任务完成后写 checkpoint，崩溃后从最后检查点恢复
5. **规则引擎可扩展** — 添加新验收规则 = 新增一个 YAML 文件，不改代码不改 prompt

---

## 2. 整体架构

### 2.1 角色分工

| 角色 | 实体 | 职责 |
|------|------|------|
| 调度中心 | **OpenClaw** | cron 轮询、状态机推进、Agent 调度、飞书通知、心跳监控 |
| 规划器 | **Claude Code** (Opus) | 读 Issue 需求 → 拆解子任务 → 定义验收标准 → 分流 Claude/Codex |
| 实现器 | **Claude Code** / **Codex** | 按子任务 spec 实现代码、自测、创建 PR |
| 验收器 | **GitHub Actions** (L1+L2) + **Claude Code** (L3) | CI/E2E 跑在 Actions runner；LLM 评审跑在本地 |
| 通知通道 | **飞书** (via OpenClaw) | 双向消息：通知人工 + 接收人工回复（approve/reject/问题） |
| 代码托管 | **GitHub** | Issue 需求跟踪、PR 代码审查、label 状态机 |

### 2.2 架构全景

```
       👤 人工                          📱 飞书
    (GitHub / 飞书)                  (双向消息)
         |                              |
    Issue/Comment/Approve          通知 + 回复
         |                              |
         v                              v
    ┌─────────────────────────────────────────┐
    │           GitHub (Issues · PRs · Code)  │
    └──────────────────┬──────────────────────┘
                       |
              轮询 Issue + gh API 操作
                       |
    ┌──────────────────v──────────────────────┐
    │          🦞 OpenClaw                     │
    │   Dispatcher · Scheduler · Monitor      │
    │   Gateway :18799 · Cron · Feishu Channel│
    └──┬───────────┬──────────────┬───────────┘
       |           |              |
  调度: claude CLI  调度: codex   触发: workflow_dispatch
       |           |              |
       v           v              v
   🧠 Claude    ⚡ Codex      ⚙️ GitHub Actions
   Code                       CI (L1) · E2E (L2)
   (Planner·Coder·Validator-L3)
```

### 2.3 Issue 生命周期状态机

每个状态对应一个 Issue label，状态转移由 OpenClaw cron 巡检驱动：

```
new → planning → plan-review → implementing → validating → human-review → done
                     ↑              ↑    ↑         |
                     |              |    └── fail → fix (最多3轮)
                     |              |
                     └── blocked ←──┘ (需要人工澄清时)
                          |
                          └── 人回复后恢复到之前状态
```

| 状态 | Label | 触发条件 | 执行动作 |
|------|-------|----------|----------|
| new | `harness:new` | 人工创建 Issue + 打 label | OpenClaw 调用 Claude Planner |
| planning | `harness:planning` | OpenClaw 检测到 new | Claude 拆解子任务，输出 plan.json |
| plan-review | `harness:plan-review` | Planner 完成 | 等待人工审批（飞书通知） |
| implementing | `harness:implementing` | 人工 `/approve` | OpenClaw 按 plan 逐个分发子任务 |
| validating | `harness:validating` | 所有子任务完成 + PR 创建 | L1→L2→L3 三层验收 |
| human-review | `harness:human-review` | Validator PASS | 等待人工最终确认（飞书通知） |
| done | `harness:done` | 人工 PR approve | merge PR → close Issue |
| blocked | `harness:blocked` | 需人工澄清 / 超限 | 飞书通知，人回复后恢复 |

---

## 3. 任务分流：Claude / Codex 路由

Planner 拆解子任务时，每个子任务附带 `executor` 字段：

### 3.1 分流规则

| 执行器 | 适用场景 | 特征 |
|--------|----------|------|
| **Claude Code** | 新模块架构设计、Prompt 工程、数据模型变更、安全代码、核心算法、跨模块 bug fix | 高决策密度 · 高风险 · 架构性 |
| **Codex** | 已有接口实现、单元/集成测试、UI 页面、CRUD 模板代码、CI/CD 配置、文档生成 | 低风险 · 高开发量 · 模板化 |

### 3.2 plan.json 格式

```json
{
  "issue": 95,
  "title": "实现 Skill 评分缓存",
  "subtasks": [
    {
      "id": "T1",
      "title": "设计 data model 和接口契约",
      "executor": "claude",
      "complexity": "high",
      "risk": "high",
      "reason": "新增数据模型，影响下游所有模块",
      "depends_on": [],
      "acceptance": ["models.py 通过 type check", "契约文档已更新"]
    },
    {
      "id": "T2",
      "title": "实现 crawler 接口",
      "executor": "codex",
      "complexity": "medium",
      "risk": "low",
      "reason": "接口已由 T1 定义，纯实现",
      "depends_on": ["T1"],
      "acceptance": ["pytest tests/test_crawler.py 全绿", "覆盖率 > 80%"]
    }
  ]
}
```

---

## 4. Validator 三层验收管线

PR 创建后自动触发，逐层执行，任一 required 规则 FAIL 则整体 FAIL 并退回。

### 4.1 三层结构

| 层级 | 名称 | 执行环境 | 耗时 | 内容 |
|------|------|----------|------|------|
| **L1** | CI 基础检查 | GitHub Actions | ~2 min | lint (ruff)、type check、unit tests (pytest)、coverage >= 80% |
| **L2** | E2E 功能验证 | GitHub Actions + Playwright | ~5 min | 启动应用、核心交互链路测试、空状态/错误态、截图取证 |
| **L3** | LLM 评审 | 本地 Claude Code | ~3 min | diff 审查、与 plan.json 验收标准对照、安全扫描、架构一致性 |

### 4.2 Validator 输出格式（PR comment）

```
【VALIDATOR】验收报告

## 结论: ✅ PASS (8/8 通过)

| 层级 | 检查项 | 结果 | 耗时 |
|------|--------|------|------|
| L1   | ruff lint | ✅ | 12s |
| L1   | pytest (47 tests) | ✅ | 38s |
| L1   | coverage 87% | ✅ | - |
| L2   | Dashboard 页面加载 | ✅ | 4s |
| L2   | 评测触发反馈 | ✅ | 6s |
| L3   | diff 与验收标准一致 | ✅ | - |
| L3   | 无安全漏洞 | ✅ | - |
| L3   | 架构一致性 | ✅ | - |

→ 自动切换到 human-review，等待人工最终确认
```

### 4.3 失败处理与自动修复循环

```
Validator FAIL → PR comment: 问题清单
    ↓
Coder 读 FAIL 报告 → 修复 → push 新 commit
    ↓
Validator 自动重新触发
    ↓
最多 3 轮自动修复 → 超限后 escalate 给人（harness:blocked）
```

**自动修复范围**: L1 失败（lint/test/type 错误）、L2 失败（交互链路断裂）、L3 minor issues  
**必须人工介入**: 需求理解偏差、架构决策分歧、3 轮修复未通过、涉及外部服务/秘钥配置

---

## 5. Validator 规则引擎（可扩展）

Validator 自身**不硬编码任何业务规则**。它是一个规则引擎 — 从规则目录加载 YAML 规则文件，按层级逐条执行检查。

**添加新规则 = 新增一个 YAML 文件。不改代码，不改 prompt，不需要开发者介入。**

### 5.1 规则目录结构

```
.harness/
  rules/
    _schema.yaml          # 规则文件的 JSON Schema 定义
    _template.yaml        # 新建规则模板
    L1-ci/                # Layer 1: CI 基础检查
      lint.yaml
      typecheck.yaml
      unit-tests.yaml
      coverage.yaml
    L2-e2e/               # Layer 2: E2E 功能验证
      page-accessible.yaml
      core-interaction.yaml
      empty-states.yaml
    L3-review/            # Layer 3: LLM 评审
      diff-vs-acceptance.yaml
      security-scan.yaml
      architecture-consistency.yaml
      no-design-notes.yaml
    project/              # 项目专属规则（不随框架升级覆盖）
      claw-coach-eval-quality.yaml
      claw-coach-llm-no-fallback.yaml
```

### 5.2 规则文件格式

每条规则是一个自描述的 YAML 文件，Validator 引擎逐条加载并执行。

#### L1 规则示例: coverage.yaml

```yaml
id: l1-coverage
layer: L1
name: "测试覆盖率检查"
severity: required    # required | recommended | info
type: command         # command | grep | llm
command: |
  pytest --cov=src --cov-report=json -q
  python3 -c "
    import json
    d = json.load(open('coverage.json'))
    pct = d['totals']['percent_covered']
    print(f'COVERAGE:{pct:.1f}')
    exit(0 if pct >= 80 else 1)
  "
pass_pattern: "COVERAGE:"
fail_message: "测试覆盖率低于 80%"
```

#### L3 规则示例: no-design-notes.yaml

```yaml
id: l3-no-design-notes
layer: L3
name: "页面无设计稿残留文字"
severity: required
type: llm
prompt: |
  检查以下 diff 中是否有设计稿备注、占位文字、开发者注释被渲染到了 UI:
  - "TODO", "FIXME", "placeholder"
  - 设计工具生成的说明文字
  - Lorem ipsum 占位符
  只检查用户可见的 UI 输出，代码注释不算。
context:
  - diff               # 自动注入 PR diff
  - screenshots         # 自动注入 E2E 截图
pass_criteria: "未发现设计稿残留"
fail_criteria: "发现残留文字"
```

#### 项目专属规则示例: claw-coach-llm-no-fallback.yaml

```yaml
id: proj-llm-no-fallback
layer: L3
name: "LLM 调用禁止硬编码兜底"
severity: required
type: llm
prompt: |
  检查 diff 中所有涉及 LLM 调用的代码路径:
  - 是否有 except Exception 后返回硬编码默认值
  - 是否有 try/except 静默吞掉 LLM 错误
  - JSON 解析失败是否只捕获 json.JSONDecodeError
  这是本项目的核心原则: LLM 请求是强依赖，不得用硬编码兜底（见 CLAUDE.md 原则 1）。
context:
  - diff
  - file:CLAUDE.md      # 加载项目规则作为参考
pass_criteria: "未发现硬编码兜底"
fail_criteria: "存在 LLM 错误静默降级"
added_by: "lin"
added_at: "2026-04-05"
reason: "Issue #42 教训: mock 通过但 prod LLM 故障无感知"
```

### 5.3 三种规则类型

| 类型 | 判定方式 | 适用场景 |
|------|----------|----------|
| **command** | 执行 shell 命令，根据 exit code 判断 PASS/FAIL | lint、test、build、coverage 等确定性检查 |
| **grep** | 在 diff/文件中搜索模式匹配，命中则 FAIL | 禁止 console.log、禁止 hardcoded secrets、检查 TODO 残留 |
| **llm** | 将 context + prompt 发给 LLM，由 LLM 判断 PASS/FAIL | 主观质量评审、架构一致性、设计规范遵从 |

### 5.4 严重性级别

| 级别 | 效果 |
|------|------|
| **required** | FAIL 则整体 FAIL，必须修复 |
| **recommended** | FAIL 不阻塞，但在报告中标 WARN |
| **info** | 仅在报告中展示，不影响结论 |

### 5.5 人工扩展规则流程

1. **发现问题** — 验收时发现 Validator 没检查到的问题
2. **创建规则文件** — `cp .harness/rules/_template.yaml .harness/rules/L2-e2e/trigger-feedback.yaml` → 填写 id/name/type/prompt
3. **Commit & 生效** — 规则文件 commit 到 repo 后，下次 Validator 运行时自动加载。无需修改任何代码或 workflow
4. **规则也受版本管理** — `added_by / added_at / reason` 全部可追溯。规则过时了？直接删文件或加 `enabled: false`

---

## 6. 独立项目结构

### 6.1 框架 vs 消费方

```
project-harness/                    (独立 repo · 框架代码 · 通用能力)
├── .github/workflows/
│   └── harness-ci.yml              # CI/E2E workflow（workflow_dispatch 触发）
├── engine/
│   ├── dispatcher.py               # 状态机 + label 管理
│   ├── validator.py                # 规则引擎（加载 + 执行）
│   ├── router.py                   # Claude/Codex 分流决策
│   ├── executor.py                 # 执行器包装（心跳 + checkpoint）
│   └── notifier.py                 # 通知适配器（飞书/Slack）
├── rules/                          # 内置通用规则（所有项目可用）
│   ├── _schema.yaml
│   ├── _template.yaml
│   ├── L1-ci/
│   ├── L2-e2e/
│   └── L3-review/
├── prompts/                        # Agent 角色 prompt 模板
│   ├── planner.md
│   ├── coder.md
│   └── validator.md
├── skills/
│   └── harness-dispatcher/         # OpenClaw Skill
│       ├── SKILL.md
│       └── projects/               # 项目配置
├── docs/
│   ├── SETUP.md                    # 接入指南
│   ├── RULES.md                    # 规则扩展规范
│   └── ARCHITECTURE.md
├── CLAUDE.md                       # Claude 必读
└── install.sh                      # 一键接入脚本
```

```
Claw-Coach/                         (消费方 · 业务项目)
├── .harness/
│   ├── config.yaml                 # 项目级配置
│   ├── rules/                      # 项目专属规则
│   │   ├── llm-no-fallback.yaml
│   │   └── eval-quality.yaml
│   └── issues/                     # 运行时状态（gitignore）
│       └── 95/
│           ├── plan.json
│           └── progress.json
├── .github/workflows/
│   └── harness-ci.yml              # 引用 harness workflow
└── CLAUDE.md                       # 包含 harness 使用说明
```

### 6.2 接入方式

消费方 `.github/workflows/harness-ci.yml`:

```yaml
name: Harness CI
on:
  workflow_dispatch:
    inputs:
      issue_number:
        required: true
      validation_level:
        required: true    # "L1" | "L1+L2"

jobs:
  validate:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - name: L1 - CI Checks
        run: |
          pip install -r requirements.txt
          ruff check src/
          pytest tests/ --cov=src --cov-report=json
      - name: L2 - E2E (if requested)
        if: contains(inputs.validation_level, 'L2')
        run: |
          pip install playwright && playwright install
          python3 engine/e2e_runner.py \
            --rules .harness/rules/L2-e2e/ \
            --screenshots .harness/artifacts/
      - name: Report Results
        run: gh pr comment $PR_NUMBER --body-file ci-report.md
```

消费方 `.harness/config.yaml`:

```yaml
project: claw-coach
repo: aslldab1/Claw-Coach

planner:
  model: claude-opus-4-6
coder:
  claude_model: claude-sonnet-4-6
  codex_enabled: true
validator:
  l1_enabled: true
  l2_enabled: true
  l3_enabled: true
  l3_model: claude-sonnet-4-6
  max_fix_rounds: 3

notify:
  provider: openclaw
  channel: "#dev-harness"
```

### 6.3 三层文档保障

| 文档 | 位置 | 读者 | 内容 |
|------|------|------|------|
| **harness/CLAUDE.md** | 框架 repo | Claude 开发 harness 时 | 架构总览、规则引擎机制、状态机规则、规则扩展规范 |
| **harness/docs/RULES.md** | 框架 repo | 人/Claude 添加规则时 | YAML Schema 定义、每种 type 示例、severity 指南、FAQ |
| **消费方 CLAUDE.md 追加段** | 业务 repo | Claude 在业务项目中 | 本项目已接入 harness、专属规则在 .harness/rules/、新增规则按格式 |

---

## 7. OpenClaw 集成与交互链路

### 7.1 安装 Harness Skill 到 OpenClaw

```bash
# 1. 安装 Skill 到 OpenClaw
cp -r project-harness/skills/harness-dispatcher ~/.openclaw/workspace/skills/
openclaw gateway restart

# 2. 注册定时轮询（每 5 分钟）
openclaw cron add \
  --name "harness-patrol" \
  --cron "*/5 * * * *" \
  --tz "Asia/Shanghai" \
  --message "执行 harness 巡检：扫描所有接入项目的 harness Issue，推进状态机"

# 3. 项目配置
# ~/.openclaw/workspace/skills/harness-dispatcher/projects/claw-coach.yaml
```

### 7.2 完整交互链路（15 步）

#### 阶段 1：需求进入

1. **👤 人工** 创建 Issue + label `harness:new` (via GitHub UI)
2. **🦞 OpenClaw** cron 巡检发现新 Issue（<= 5 min）— `gh api` 扫描 `label=harness:new`
3. **🦞 OpenClaw** acquire lock → 写 progress.json → 调用 Claude Planner
4. **🧠 Claude** 读 Issue → 拆解子任务 → 输出 plan.json + Issue comment
5. **🦞 OpenClaw** 切 label → `harness:plan-review` → **飞书**: "方案已出 #95，3 个子任务，请审批 → [链接]"

#### 阶段 2：人工审批

6. **👤 人工** 审批方式（任选一）：
   - A. GitHub Issue 评论 `/approve`
   - B. 飞书直接回复 "approve" → OpenClaw 接收 → 代发 GitHub comment
7. **🦞 OpenClaw** cron 检测到 `/approve` → 切 label → `harness:implementing`

#### 阶段 3：实现

8. **🦞 OpenClaw** 读 plan.json → 按依赖顺序逐个分发子任务：
   - T1 `executor=claude` → OpenClaw 调用 `claude-code --print` → checkpoint
   - T2 `executor=codex` → OpenClaw 调用 `codex --quiet` → checkpoint
   - T3 `executor=codex` → OpenClaw 调用 Codex → checkpoint
9. **🦞 OpenClaw** 全部完成 → 创建 PR → 切 label → `harness:validating`

> 容错：T2 崩溃 → OpenClaw heartbeat 检测 → 下轮 cron 从 T2 checkpoint 续跑

#### 阶段 4：验收

10. **🦞 OpenClaw** 触发验收管线：
    - L1+L2 → OpenClaw 触发 GitHub Actions `workflow_dispatch`（CI/E2E 适合 Actions runner）
    - L3 → OpenClaw 本地调用 Claude Validator（LLM 评审在本地更灵活）
11. **🦞 OpenClaw** 汇总 L1+L2+L3 结果 → PR comment 发报告
    - FAIL → OpenClaw 调用 Coder 修复 → 重新验收（最多 3 轮）
    - PASS → 切 label → `harness:human-review`

#### 阶段 5：交付

12. **🦞 OpenClaw** → **飞书**: "自动验收通过 #95 (8/8 PASS)，请最终确认 → [PR]"
13. **👤 人工** PR approve（GitHub 或飞书回复）
14. **🦞 OpenClaw** merge PR → close Issue → 切 label → `harness:done`
15. **🦞 OpenClaw** → **飞书**: "#95 已完成并合并" → 检查有无下一个子 Issue → 有则继续

### 7.3 飞书双向通道

OpenClaw 原生 Feishu Channel 不只是通知，是完整的交互通道：

| 操作 | 原方案（单向） | 新方案（双向） |
|------|---------------|---------------|
| 审批 | 人必须打开 GitHub → 找 Issue → 写 /approve | 飞书直接回复 "approve" |
| 提问 | 人必须去 GitHub comment | 飞书回复问题 → OpenClaw 转 GitHub comment |
| 暂停 | 手动改 label | 飞书回复 "暂停" → 自动 blocked |

---

## 8. 容错与自动恢复

### 8.1 触发模型：轮询优先 + Webhook 加速

| 通道 | 角色 | 特点 |
|------|------|------|
| **OpenClaw Cron（主）** | 每 5 分钟扫描 `harness:*` Issue | 可靠：webhook 全丢失也能 5 min 内恢复 |
| **Webhook（辅）** | issue.labeled / issue_comment / PR 事件 | 实时：人 approve 后秒级启动 |

两个通道调用**完全相同的幂等 Dispatcher 函数**。

### 8.2 并发锁

防止 cron 和 webhook 同时处理同一 Issue：

- Dispatcher 开始前检查 `progress.json` 的 `locked_by` 字段
- 有 lock 且未超时（< 15 min）→ 跳过
- 有 lock 但已超时 → 视为 runner 崩溃，接管
- 无 lock → 写入 lock → 开始处理

### 8.3 检查点与断点续跑

progress.json 结构：

```json
{
  "issue": 95,
  "phase": "implementing",
  "locked_by": null,
  "locked_at": null,
  "attempt": 2,
  "max_attempts": 3,
  "subtasks": [
    {"id": "T1", "status": "done", "commit_sha": "a1b2c3d", "completed_at": "..."},
    {"id": "T2", "status": "running", "started_at": "...", "error": null},
    {"id": "T3", "status": "pending"}
  ],
  "validation_rounds": [
    {"round": 1, "result": "fail", "issues": ["L1: 2 tests failed"], "at": "..."}
  ]
}
```

恢复逻辑：
1. 读 progress.json
2. 发现 T2 status="running" 但无 lock → 上次执行被中断
3. 检查 T2 是否有 commit_sha → 有则实际已完成，推进 T3
4. 无 commit_sha → T2 需要重跑，reset status="pending"
5. 所有已 "done" 的子任务**不重跑**

### 8.4 故障场景与自动恢复矩阵

| 故障场景 | 检测方式 | 自动恢复 | 兜底 |
|---------|---------|---------|------|
| Webhook 丢失 | Cron 轮询发现 label 未处理 | Cron 自动补执行（<= 5min） | — |
| Claude 限流 (429) | CLI 返回特定 exit code | 指数退避（30s→60s→120s），最多 3 次 | blocked + 飞书通知 |
| Token 耗尽 | CLI 返回 token limit error | 保存检查点 → 下次 cron 从检查点续跑 | 飞书通知 "token 额度不足" |
| Runner 崩溃 / OOM | Lock 超时（>15min 无 heartbeat） | 下次 cron 接管：释放 lock → 从检查点恢复 | 连续 3 次 → blocked |
| 子任务做了一半 commit | 有 commit 但 status != done | 检查 commit 完整性 → 完整标 done，否则 revert + 重跑 | 人工判断 |
| GitHub API 限流 | HTTP 403 / rate limit header | 等 reset 时间后重试 | — |
| Codex 超时/失败 | Codex CLI exit code | 重试 1 次 → 降级为 Claude 执行 | blocked |
| Validator-Coder 死循环 | validation_rounds >= max | 超 3 轮停止自动修复 | blocked + 飞书 "需人工介入" |
| Label 状态不一致 | progress.json phase != label | 以 progress.json 为准，修正 label | — |

### 8.5 超时催促

| 状态 | 超时 | 动作 |
|------|------|------|
| plan-review | 48h | 飞书二次提醒 |
| blocked | 24h | 飞书催促 |
| human-review | 24h | 飞书催促 |

### 8.6 容错保障总结

- **不丢任务** — Cron 兜底，webhook 丢失最多延迟 5 min
- **不重复执行** — Lock 机制 + 幂等 Dispatcher
- **不丢进度** — 每个子任务完成后 checkpoint，崩溃后断点续跑
- **不卡死** — 心跳超时自动接管，修复超限自动 escalate
- **不花冤枉钱** — 已完成子任务不重跑，限流时退避而非盲目重试
- **状态单一来源** — progress.json 是 source of truth，label 不一致时自动修正

---

## 9. GitHub Actions 精简角色

Actions 只做它最擅长的事：跑 CI 和 E2E。

仅保留一个 workflow `harness-ci.yml`，由 OpenClaw 通过 `gh api` 触发 `workflow_dispatch`。

---

## 10. 多 Agent 架构

每个 Agent 是独立的 Claude Code / Codex 调用，通过 git artifacts 传递上下文（参考 Anthropic 文章的 context reset 策略）。

| Agent | 实体 | 职责 |
|-------|------|------|
| **Planner** | Claude Code (Opus) | 读 Issue → 拆解子任务 → 定义验收标准 → 分类 Claude/Codex |
| **Coder** | Claude Code / Codex | 读子任务 spec → 实现代码 → 自测 → 创建 PR |
| **Validator** | Claude Code + Playwright | CI 检查 + E2E 功能测试 + LLM 评审 → PASS/FAIL 报告 |
| **Dispatcher** | OpenClaw Skill | Label 管理 + 状态转移 + 调度 + 通知 + 幂等性保障 |

Agent 之间**不共享 context window**，通过以下 artifacts 传递信息：
- `plan.json` — Planner → Coder
- `progress.json` — Dispatcher ↔ 所有 Agent
- PR diff + Issue comments — Validator → Coder（修复反馈）
- Validator report (PR comment) — Validator → Human

---

## 11. 关键决策记录

| 决策 | 选择 | 理由 |
|------|------|------|
| 调度中心 | OpenClaw（非 GitHub Actions） | OpenClaw 原生 cron/心跳/飞书通道/多 Agent 编排，不需要重新造轮子 |
| 触发模型 | 轮询优先 + webhook 加速 | webhook 容错差（丢失即丢任务），轮询可靠但延迟 5 min，两者互补 |
| Validator 实现 | YAML 规则引擎（非硬编码） | 规则持续增长，硬编码会导致 prompt 腐化不可维护 |
| L1+L2 执行环境 | GitHub Actions | CI/E2E 需要干净环境 + 隔离，Actions runner 原生支持 |
| L3 执行环境 | 本地 Claude Code | LLM 评审需要灵活上下文，本地调用更方便调试和迭代 |
| 项目结构 | 独立 repo + 消费方安装 | 一次开发，多项目复用；升级不影响消费方专属规则 |
| Codex 降级策略 | 失败后降级为 Claude | 保证任务不卡死，Claude 兼容所有 Codex 任务（反之不行） |
| 状态 source of truth | progress.json（非 label） | Label 可能被人手动改或 API 限流导致不一致，progress.json 由框架完全控制 |
