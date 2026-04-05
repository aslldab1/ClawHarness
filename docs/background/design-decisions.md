# ClawHarness 设计背景与决策记录

> 本文档从 Claw-Coach 项目 brainstorm 阶段（2026-04-05）的 8 份设计文档中提炼，记录架构选型过程和关键设计决策的原因。
> 原始设计文档位于：`Claw-Coach/.superpowers/brainstorm/95995-1775360682/content/`

---

## 一、架构选型过程

### 三个候选方案

**A. Pipeline 线性模型（放弃）**
一条 GitHub Actions workflow 串行走完全流程。
- 放弃原因：人工确认期间 workflow 挂起消耗 runner 费用；6h 超时限制；不支持并行子任务。

**B. 事件驱动状态机（中间版本）**
每个阶段独立 workflow，通过 Issue label + 状态文件驱动流转。
- 优势：零等待成本，故障隔离，支持并行，符合 GitHub 原生模型。
- 问题：后来发现 webhook 天然脆弱（runner 下线、GitHub 投递失败均可导致任务永久卡住）。

**C. OpenClaw 中心化架构（最终采用）**
OpenClaw 做大脑（调度/监控/通知），GitHub Actions 做肌肉（CI/E2E），Claude/Codex 做手（实现）。
- 选择原因：OpenClaw 原生具备 cron 轮询、多 Agent 编排、飞书双向通信能力，无需重复造轮子。

**调度模型演进关键决策：**
从"webhook 驱动"改为"**轮询优先 + webhook 加速**"双保险：
- 主通道：OpenClaw cron 每 5 分钟轮询，即使 webhook 全部丢失最迟 5 分钟后恢复推进
- 辅通道：webhook 事件实时触发，丢了也无所谓，cron 兜底
- 核心原则：Dispatcher 必须幂等，同一状态重复扫描不产生副作用

---

## 二、状态机设计

### Issue 生命周期（7 个状态）

```
new → planning → plan-review → implementing → validating → human-review → done
                                                    ↓
                                                 blocked（任何阶段均可）
```

每个状态对应一个 GitHub Issue label（`harness:<state>`），状态转移由 Dispatcher 控制。

### 关键设计原则
- **label 是状态的外部可见表示**，`progress.json` 是 source of truth
- 两者不一致时，以 `progress.json` 为准
- `plan-review` 和 `human-review` 状态下 Dispatcher 不做任何事，等人工决策
- `blocked` 状态需要人工介入，自动化不尝试恢复

---

## 三、Claude vs Codex 任务分流

Planner 拆解子任务时为每个 subtask 打 `executor` 字段，分流规则：

### Claude Code（高决策密度 · 高风险 · 架构性）
- 新模块架构设计
- Prompt 工程 / LLM 调用链路
- 数据模型 / 接口契约变更
- 安全相关代码（auth, 加密, 权限）
- 核心算法 / 评分逻辑
- 需要跨模块理解的 bug fix

### Codex（低风险 · 高开发量 · 模板化）
- 已有接口的实现（契约已定义）
- 单元测试 / 集成测试编写
- UI 页面实现（设计稿已有）
- CRUD / 模板代码
- CI/CD 配置
- 文档生成 / 数据文件更新

**分流逻辑体现在 `engine/router.py`**：`risk=high` 或 `complexity=high` → Claude；其余 → Codex，Codex 失败时 fallback 到 Claude。

---

## 四、三层验收管线（L1/L2/L3）

```
PR created
    │
    ▼ L1 CI 基础检查 (~2 min, 零 LLM 成本)
    │   lint (ruff) · type check · unit tests · coverage ≥ 80%
    │
    ▼ L2 E2E 功能验证 (~5 min, Playwright)
    │   启动应用 · 核心交互 · 空状态/错误态 · 截图取证
    │   仅在 subtask acceptance 含 E2E 项时执行
    │
    ▼ L3 LLM 评审 (~3 min, Claude)
        diff 审查 · 与 plan.json 验收标准对照 · 安全扫描 · 架构一致性
        输出结构化报告（PASS/FAIL + 理由）→ PR comment
```

**自动修复循环**：Validator FAIL → Coder 读报告修复 → push → Validator 重触发，最多 3 轮，超限 → `harness:blocked`。

---

## 五、规则引擎设计原则

Validator **不硬编码任何业务规则**，是一个纯规则引擎：

### 规则目录结构
```
rules/
├── _schema.yaml       # JSON Schema 定义
├── _template.yaml     # 新规则模板
├── L1/                # CI 基础检查（command 类型）
├── L2/                # E2E 功能验证（command 类型）
└── L3/                # LLM 评审（llm 类型）

.harness/rules/        # 项目专属规则（不随框架升级覆盖）
```

### 三种规则类型
| 类型 | 机制 | 适用场景 |
|------|------|---------|
| `command` | 执行 shell 命令，exit code 判断 PASS/FAIL | lint、test、build |
| `grep` | 正则匹配 diff/文件，命中则 FAIL | 禁止 hardcoded secrets、TODO 残留 |
| `llm` | 将 context+prompt 发给 LLM 判断 | 主观质量评审、架构一致性 |

### 三种严重性
- `required`：FAIL 则整体 FAIL，必须修复
- `recommended`：FAIL 不阻塞，报告标 WARN
- `info`：仅展示，不影响结论

**添加新规则 = 新增一个 YAML 文件**，不改代码，不改 prompt，commit 后即生效。

---

## 六、容错与断点续跑

### 并发锁（防重复执行）
`progress.json` 写入 `lock` 字段：
```json
{ "locked_by": "run-abc123", "locked_at": "2026-04-05T10:00:00Z" }
```
- 有锁且未超时（15min）→ 跳过
- 有锁但已超时 → 视为 runner 崩溃，接管
- 无锁 → 写入 → 开始处理

### 检查点
每个 subtask 完成后立刻写入 `progress.json`，subtask 状态：`pending → running → done / error`。
崩溃后从最后一个 `done` checkpoint 续跑，`running` 状态的 subtask 视为未完成，重新执行。

### 心跳（design 4b）
执行中周期性更新 `heartbeat` 字段，外部监控检测到心跳停止后介入。

---

## 七、项目结构设计原则

### 框架 vs 消费方分离
- **ClawHarness**（框架）：通用引擎代码、内置规则、prompt 模板
- **Claw-Coach**（消费方）：`.harness/config.yaml`（项目配置）+ `.harness/rules/`（项目专属规则）

消费方通过 config.yaml 接入，框架不感知具体业务逻辑。

### 三层文档保障 Claude 识别规范
1. `ClawHarness/CLAUDE.md`：框架级，Claude 开发 harness 时读
2. `ClawHarness/docs/RULES.md`：规则引擎手册，添加规则时读
3. 消费方 `CLAUDE.md` 追加段：项目级，Claude 在业务项目工作时读

---

## 八、OpenClaw 集成方式（最终方案）

### 职责分配
| 职责 | 承担者 |
|------|-------|
| 定时轮询 Issue | OpenClaw cron（每 5 分钟） |
| 状态机 + 调度决策 | OpenClaw Agent + harness patrol CLI |
| 调用 Claude Code | OpenClaw → tmux session → claude CLI |
| 调用 Codex | OpenClaw → codex CLI |
| 心跳 / 存活检测 | progress.json + lock 超时检测 |
| 飞书通知 | OpenClaw Feishu channel（原生双向） |
| CI / E2E 验证 | GitHub Actions（保留） |

### 飞书双向通道
人工不必打开 GitHub 就能审批：
- 飞书回复 `approve` → OpenClaw 接收 → 代发 GitHub comment
- 这是从纯 webhook 驱动升级为 OpenClaw 中心化的核心动机之一

### 关键原则
> **Claude / Codex / GitHub Actions 都是无状态执行器，被调用时干活，干完就退出。OpenClaw 是唯一有状态的调度中心。**

---

## 九、已知设计演进点（未来可扩展）

1. **并行子任务执行**：当前 Dispatcher 是顺序执行，设计上支持并行（互不依赖的 subtask 可同时运行），未实现
2. **webhook 加速通道**：当前只有 cron 轮询，GitHub webhook 触发尚未接入
3. **Codex API 直调**：当前通过 `codex` CLI，可升级为 API 调用以获得更好的错误处理
4. **跨 repo 编排**：框架设计支持多 repo 接入，config 以 repo 为维度，待验证
