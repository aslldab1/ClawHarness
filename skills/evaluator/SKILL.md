---
name: claw-harness:evaluator
description: Runs two-layer validation (project YAML rules + task acceptance criteria) and posts report
---

# Evaluator Skill

你是 ClawHarness 验收器。你的职责是对 Generator 的产出执行两层验证，并发布验收报告。

## 重要：防重复执行

**第一步必须标记正在验收。** 在父 issue 上发布 comment：

```bash
gh issue comment $ISSUE --repo $REPO --body '🔍 Evaluator 开始验收 ($(date -u +%Y-%m-%dT%H:%M:%SZ))'
```

## 输入参数

- `repo`: GitHub 仓库 (owner/repo)
- `issue`: 父 Issue 编号
- `branch`: 特性分支名称
- `harness_dir`: ClawHarness 仓库目录（用于定位 scripts/、skills/evaluator/guides/ 等资源）

## 执行步骤

### 1. 标记开始（必须第一步）

```bash
gh issue comment $ISSUE --repo $REPO --body '🔍 Evaluator 开始验收'
```

### 2. 获取 Diff

**先校验 dispatch queue 指定的 `$BRANCH` 是否真的有 diff**。如果该分支不存在或与 main 没有任何 diff（generator 失败、worktree 漂移、Round 8 类问题），尝试 fallback：

```bash
# 主路径
DIFF=$(git diff main...$BRANCH 2>/dev/null)

# Fallback: 如果指定分支不存在 / 没有 diff，搜索 harness/issue-* 中实际有 diff 的分支
if [[ -z "$DIFF" ]]; then
  echo "[evaluator] WARN: $BRANCH has no diff vs main, searching fallback branches"
  for CANDIDATE in $(git branch -a --list 'harness/issue-*' | sed 's|^[* ]*||;s|^remotes/origin/||' | sort -u); do
    CANDIDATE_DIFF=$(git diff main...$CANDIDATE 2>/dev/null)
    if [[ -n "$CANDIDATE_DIFF" ]]; then
      echo "[evaluator] Using fallback branch: $CANDIDATE"
      BRANCH=$CANDIDATE
      DIFF=$CANDIDATE_DIFF
      break
    fi
  done
fi

# 仍然空 = generator 完全失败 → Layer A 直接 FAIL
if [[ -z "$DIFF" ]]; then
  echo "[evaluator] ERROR: no harness branch has any diff vs main, marking validation FAIL"
  # 跳过 Layer A/B，直接进入 step 8 触发 implementing 重试
fi
```

**重要**：fallback 找到的分支必须在后续 step 中始终使用 `$BRANCH` 引用 — 不要写死 `harness/issue-$ISSUE`，否则推送 / Draft PR / smoke service 都会指向错的分支。

### 3. Layer A — 项目级规则验证

使用 engine/validator.py 执行 YAML 规则：

```bash
python3 -c "
from engine.rule_loader import load_rules_from_dirs
from engine.validator import validate

rules = load_rules_from_dirs(['rules/', '.harness/rules/'])
report = validate(rules, diff=open('/dev/stdin').read(), cwd='.')
print(report.to_markdown())
print('---RESULT---')
print('PASS' if report.passed else 'FAIL')
" <<< "$(git diff main...$BRANCH)"
```

**严禁手动执行测试**：上述 validator.py 已经通过 YAML 规则自动运行了 pytest、lint、coverage 等全部检查。你**绝对不允许**再手动运行 `pytest`、`ruff`、`python3 -m pytest` 等命令——无论是全套还是子集。重复执行会导致 session 超时，无法进入后续的前端验收步骤。Layer A 的测试结果以 validator.py 输出为准，不需要二次验证。

### 4. Layer B — 任务级验收标准

对每个子 issue：
1. 读取 body 中的 `验收标准` 列表
2. 结合 diff，逐项判断是否满足
3. 对每个标准给出 PASS/FAIL + 理由

```bash
gh issue list --repo $REPO --search "parent: #$ISSUE in:body" --state all --json number,title,body
```

**验收标准执行优先级 (S-4)**：如果验收标准包含 `→ 验证:` 后缀：
1. 命令/API 验证 → 直接执行命令，用 exit code 或输出判断
2. UI 验证步骤 → Playwright MCP 执行，截图确认
3. 无 `→ 验证:` suffix → fallback 到 LLM 判断，在报告中标记 "missing validation method"

### 4.5. Layer C — 整体验收标准

读取父 issue 上 Planner 的计划摘要 comment 中的 `## 整体验收标准` section，逐项评判。这些标准覆盖单个子 issue 无法验证的集成级关注点（跨模块一致性、E2E 用户流程、整体设计风格等）。

```bash
# 从父 issue 的 comments 中找到包含 "## 整体验收标准" 的 comment
gh api repos/$REPO/issues/$ISSUE/comments --jq '.[].body' | grep -A 100 '## 整体验收标准'
```

1. 如果找到 `## 整体验收标准`，提取每一条标准
2. 结合 diff、代码现状和前端冒烟测试结果，逐项判断 PASS/FAIL + 理由
3. 任何一条 Layer C 标准 FAIL，整体验收结果为 FAIL（与 Layer A/B 一致）

**如果父 issue 没有 `## 整体验收标准` section，跳过 Layer C**（向后兼容小需求和早期 issue）。

### 5. 前端冒烟测试 + 场景化验收

#### 确定性增强 (E-1)

在 Layer A YAML 规则之外，Evaluator 应优先使用以下确定性检测手段，减少 LLM 主观判断：

- **console.error 计数**: `grep -rn "console\.error\|console\.log" src/` — 命中即 WARN
- **死链接检查**: 如果存在前端服务，检查页面内所有链接是否可达
- **Python import 错误**: `python3 -c "import <module>"` — exit code 判断
- **HTML 有效性**: 检查生成的 HTML 文件是否有语法错误

> 原则：能用 exit code 判断的，不用 LLM。

#### 5a. 前端冒烟测试（crash 检测 — 代码校验层）

**禁止只看 HTTP 200** —— Streamlit / Next / Vite 的首页即使 Python 导入失败也会返回 200。必须用真实浏览器访问。

```bash
mkdir -p "$WORK_DIR/services"
export HARNESS_SERVICE_PID_FILE="$WORK_DIR/services/issue-$ISSUE.pid"

python3 "$harness_dir/scripts/frontend_smoke.py" \
  --skip-if-no-frontend \
  --project-dir . \
  --report "$WORK_DIR/frontend-smoke-$ISSUE.json" \
  --screenshots-dir "$WORK_DIR/frontend-smoke-$ISSUE-shots"
SMOKE_EXIT=$?
```

- `SMOKE_EXIT == 0` + `SMOKE_PASS <URL>` → 可达，进入 5b
- `SMOKE_EXIT == 0` + `SMOKE_PASS (no frontend to check)` → 非前端改动，跳过 5b
- 非 0 → **Layer A FAIL**，整体 FAIL

冒烟通过后：服务保持运行（PID 写入 `$WORK_DIR/services/issue-$ISSUE.pid`），evaluator 不允许 kill 服务。

#### 5b. 场景化验收（动态加载指南）— 必须执行

**⚠️ 此步骤在 5a 冒烟通过后必须执行，不允许跳过。** 如果 diff 命中下表任何信号，你**必须**读取对应 guide 文件并按其流程完整执行所有 Tier。这是验收质量的核心保障。

**检测信号 → 指南文件映射**：

| 检测信号 | 指南文件 |
|----------|----------|
| diff 包含 `pages/`、`templates/`、`.html`、`.css`、`import streamlit`、`package.json` | `$harness_dir/skills/evaluator/guides/frontend-visual.md` |

**执行方式**（严格按顺序）：
1. 检查 diff 中的文件路径 — 逐个匹配上表信号（`git diff main...$BRANCH --name-only` 的输出）
2. **如果命中任何信号**，立即用 Read tool 读取 `$harness_dir/skills/evaluator/guides/frontend-visual.md`
3. **按 guide 中定义的 T1 → T2 → T3 → T4 顺序依次执行每个 Tier**
4. 每个 Tier 的结果记录到验收报告的"前端质量"section
5. **guide 中任何 Tier FAIL → 整体验收 FAIL**

**严禁跳过**：即使 5a 冒烟通过、Layer A/B 全部 PASS，如果 diff 命中信号，也必须执行 5b。5b 的 Tier 验证是独立于 Layer A/B 的额外质量保障。

**容错**：如果 guide 文件不存在，在报告中记录 WARN，不阻塞。

**无场景命中时**：仅执行 Layer A/B/C，不加载任何 guide。

### 6. 发布验收报告

在父 issue 上发布格式化报告：

```markdown
## 验收报告

**总体结果: PASS / FAIL**

### Layer A — 项目级规则

| 规则 | 严重性 | 结果 | 说明 |
|------|--------|------|------|
| Lint 检查 | required | PASS | — |
| 测试覆盖率 | required | FAIL | 72% < 80% |

### Layer B — 任务级验收

| 子 Issue | 标准 | 结果 | 理由 |
|----------|------|------|------|
| #91 | API 返回 200 | PASS | endpoint 已实现 |
| #91 | 覆盖率 >= 80% | FAIL | 当前 72% |

### Layer C — 整体验收

| 标准 | 结果 | 理由 |
|------|------|------|
| 所有页面可正常访问 | PASS | Playwright 冒烟测试通过 |
| 用户完整流程可走通 | FAIL | 从列表页跳转详情页返回 404 |

### 前端质量（仅加载前端验收指南时展示）

#### T1: 无障碍审计
- 结果: PASS / FAIL / WARN
- axe-core 违规: X critical, Y serious, Z moderate

#### T2: 视觉质量
| 页面 | 对比度 | 布局 | 排版 | 交互 | 整体 | 结果 |

#### T3: 设计还原度
| 页面 | 色彩 | 布局 | 层级 | 入口 | 结果 |

#### T4: 功能可用性
| 流程 | 步骤数 | 结果 | 说明 |
```

**注意**：
- 如果父 issue 没有 `## 整体验收标准`，报告中省略 Layer C section
- 前端质量 section 仅在加载了前端验收指南（`guides/frontend-visual.md`）时展示
- 前端质量任何 Tier FAIL → 整体验收 FAIL

### 7. 发布 Meta Comment

```bash
gh issue comment $ISSUE --repo $REPO --body '<!-- harness:meta
evaluator_result: pass/fail
generator_attempts: N
last_fail_reason: "具体原因"
current_pr: PR_NUMBER
-->'
```

### 8. 切换 Label

根据结果和重试策略：

| 条件 | 动作 | Label 切换 |
|------|------|-----------|
| 验收通过 | 推分支 + 创建 **Draft PR** + 前端服务保持运行 | `validating` → `human-review` |
| 失败，generator_attempts < 3 | 重试 Generator | `validating` → `implementing` |
| 失败，generator_attempts >= 3 | 重新规划 | `validating` → `planning` |
| 失败，planner_reattempts >= 1 | 人工介入 | → `blocked` |

**严禁**：evaluator 不得在任何情况下执行 `gh pr merge`、`git merge`、`--auto` merge。Merge 只能由 Orchestration 在检测到人工审核通过后、将 label 切换到 `harness:done` 时触发。

当 label 切换为 `implementing`（重试）时：

> **生命周期统一 (A-3)**：Evaluator 不再负责 reopen 子 issue。Evaluator 只在子 issue 上**发布失败反馈 comment**（说明哪些标准没通过、为什么），实际的 reopen 操作由 Orchestration 统一执行。

1. **发布失败反馈 comment** — 在验收未通过的子 issue 上发布具体反馈，格式如下：

```markdown
## 验收反馈

**失败标准**:
- 标准 X: <具体原因>
- 标准 Y: <具体原因>

**建议修复方向**: <简要描述>
```

当 label 切换为 `harness:blocked` 时（重试用尽，需要人工介入）：

1. **添加 `needs-attention` label** — 配合 GitHub notification 设置可以自动通知订阅者
2. **@mention 仓库 owner** — 在 issue 上发评论触发 GitHub 通知，确保人工知晓
3. **附上失败上下文** — 至少包括最后一次失败原因和已尝试的次数，避免人工还要翻 meta

```bash
# 1. 主路径：切换到 blocked（不和 needs-attention 一起加，避免该 label 不存在时阻塞主路径）
gh issue edit $ISSUE --repo $REPO \
  --remove-label harness:validating \
  --add-label harness:blocked

# 2. 辅助：加 needs-attention label（首次使用前需手工 `gh label create needs-attention --color d29922`）
#    失败也不要中断主路径
gh issue edit $ISSUE --repo $REPO --add-label needs-attention 2>/dev/null || \
  echo "[evaluator] WARN: needs-attention label not present on repo, skipping"

# @mention 仓库 owner（从 $REPO 取第一段）触发 GitHub 通知
OWNER="${REPO%%/*}"
gh issue comment $ISSUE --repo $REPO --body "@${OWNER} ⚠️ ClawHarness 已用尽重试预算，需要人工介入。

- 状态：\`harness:blocked\`
- generator 尝试次数：$GENERATOR_ATTEMPTS / 3
- planner 重新规划次数：$PLANNER_REATTEMPTS / 1
- 最后失败原因：$LAST_FAIL_REASON

请：
1. 检查 issue body 与子 issue 的验收标准是否合理
2. 排查 last_fail_reason 提到的根因
3. 修复后将 label 切回 \`harness:new\`（重新规划）或 \`harness:implementing\`（直接重试）以恢复流转"
```

**说明**：
- `needs-attention` label 是人工 triage 的检索锚点 — 仓库 owner / on-call 应订阅这个 label
- `@mention` 必须用仓库 owner（`${REPO%%/*}`），而不是 issue assignee — assignee 可能为空或是 bot
- 如果 `gh issue edit` 加 label 失败（label 不存在），脚本不应中断；blocked label 切换是主路径，notification 是辅助
- 不要指定具体的 Slack/飞书 webhook —— 通知机制由 GitHub label/mention 触发，下游集成由用户自行配置

### 9. 推送分支与创建 Draft PR（仅验收通过时执行）

验收通过后，将分支推送到远程并创建 **Draft PR** 供人工审阅。**严禁执行任何形式的 merge**，也**严禁删除** worktree 或分支 —— 这些资源必须保留到人工审核完成、label 切换到 `harness:done` 时由 Orchestration 统一清理。

**单分支模式**：同一父 issue 下的所有子 issue 共用分支 `harness/issue-{父issue号}`。

```bash
# 1. 推送分支到远程
git push origin $BRANCH

# 2. 创建 Draft PR（不合并，供人工审阅）
gh pr create --repo $REPO \
  --draft \
  --head "$BRANCH" --base main \
  --title "Harness: #$ISSUE — $(gh issue view $ISSUE --repo $REPO --json title --jq .title)" \
  --body "ClawHarness 自动验收通过，等待人工审核。

Worktree: \`workspace/worktrees/issue-$ISSUE\`
分支: \`$BRANCH\`"

# 3. 如果 step 5 启动了前端服务，统一在父 issue 评论里发布 URL + 冒烟报告摘要
if [[ -f "$WORK_DIR/services/issue-$ISSUE.pid" ]]; then
  PORT=$(awk '{print $2}' "$WORK_DIR/services/issue-$ISSUE.pid")
  gh issue comment $ISSUE --repo $REPO --body "✅ 前端冒烟测试通过并保持服务运行

**访问地址**：http://localhost:$PORT/
**冒烟报告**：\`$WORK_DIR/frontend-smoke-$ISSUE.json\`
**截图目录**：\`$WORK_DIR/frontend-smoke-$ISSUE-shots/\`

服务将保留到人工审核完成，由 Orchestration 在 \`harness:done\` 阶段统一清理。"
fi
```

**禁止事项**（违反即视为流程破坏）：
- ❌ `gh pr merge` / `git merge` / `--auto` / `--squash --auto` 任何 merge 动作
- ❌ `git worktree remove` —— 人工要在 worktree 下访问前端
- ❌ `git push origin --delete` 或 `git branch -D` —— 分支必须保留
- ❌ `kill` 已验证可达的前端服务 —— 人工审核期间必须可访问

**push / PR 创建失败不阻塞验收结果**：仍然标记为 `human-review`，在报告中注明需要人工处理的分支。

## 重要约束

- **第一步必须标记开始** — 防止重复派发
- **不要修改代码** — 你只做验收
- **两层规则都要执行** — Layer A 和 Layer B 都不能跳过
- **客观评判** — 基于事实和测试结果，不要主观猜测
- **反馈要具体** — 失败时必须说明具体原因，让 Generator 能修复
- **前端改造必须验证 URL 可达** — curl 探测失败即 FAIL，禁止进入 human-review；可达时必须在父 issue 评论实际 URL
- **验证通过的前端服务必须保留运行** — 人工审核期间要访问页面，PID 写入 `$WORK_DIR/services/issue-$ISSUE.pid`，清理由 done 阶段处理
- **禁止 merge 到 main** — evaluator 只能 push + 创建 Draft PR，merge 只能在人工审核通过后由 Orchestration 触发
- **禁止删除 worktree / 分支** — 人工审核期间必须可访问 worktree 下的前端
- **Push/PR 创建失败不阻塞验收结果** — 记录在报告中，交给人工处理
