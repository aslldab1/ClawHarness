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

### 4. Layer B — 任务级验收标准

对每个子 issue：
1. 读取 body 中的 `验收标准` 列表
2. 结合 diff，逐项判断是否满足
3. 对每个标准给出 PASS/FAIL + 理由

```bash
gh issue list --repo $REPO --search "parent: #$ISSUE in:body" --state all --json number,title,body
```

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

### 5. 前端冒烟测试（真实浏览器）

**禁止只看 HTTP 200** —— Streamlit / Next / Vite 的首页即使 Python 导入失败也会返回 200（错误被渲染进页面 DOM）。必须用真实浏览器访问每个页面。

**全部由 `scripts/frontend_smoke.py` 统一处理**：

```bash
mkdir -p "$WORK_DIR/services"
export HARNESS_SERVICE_PID_FILE="$WORK_DIR/services/issue-$ISSUE.pid"

python3 scripts/frontend_smoke.py \
  --skip-if-no-frontend \
  --project-dir . \
  --report "$WORK_DIR/frontend-smoke-$ISSUE.json" \
  --screenshots-dir "$WORK_DIR/frontend-smoke-$ISSUE-shots"
SMOKE_EXIT=$?
```

脚本职责（自动完成，不要手写启动命令）：

1. **自动检测框架** — Streamlit（扫 `import streamlit`）/ Node（看 `package.json`），带正确的 `PYTHONPATH`
2. **选空闲端口**（从 8501 起）**后台启动服务**
3. **自动发现页面** — Streamlit 会扫 `pages/` 目录生成所有 URL
4. **Playwright headless 访问每一页**，检查：
   - Python traceback 渲染到 DOM（`Traceback`、`ModuleNotFoundError` 等）
   - 未渲染的 HTML 泄漏（`<span class="...">` 以纯文本出现 = `unsafe_allow_html` 漏设或 `st.expander(label=html)` 误用）
   - 浏览器 console errors
   - 4xx/5xx 网络请求（已过滤 Streamlit 的 `/_stcore/health` 等良性噪音）
5. **每一页截图**，保存到 `$WORK_DIR/frontend-smoke-$ISSUE-shots/`
6. **结果判定**：
   - `SMOKE_EXIT == 0` + stdout 最后一行 `SMOKE_PASS <URL>` → 可达，进入下一步
   - `SMOKE_EXIT == 0` + `SMOKE_PASS (no frontend to check)` → 非前端改动，直接跳过本步
   - 非 0 → **Layer A FAIL**，整体 FAIL，禁止进入 human-review

**可达后的行为**：
- `HARNESS_SERVICE_PID_FILE` 已设置，脚本会自动把 `<PID> <PORT>` 写入该文件并**保留服务运行**
- evaluator **不允许** 在本 step 里 kill 服务
- 解析 stdout 的 `SMOKE_PASS http://localhost:PORT/` 拿到 URL，下一步 step 6 报告里会用到

**失败时**：
- 把 `$WORK_DIR/frontend-smoke-$ISSUE.json` 里的 `results[*].traceback_snippets / html_leaks / console_errors / failed_requests` 具体原因附到 Layer B 报告
- 把失败页面的截图路径附到报告，方便人工查看
- 脚本自己会 kill 掉启动失败的服务，不用手动清理

**本 step 不生成 issue 评论** —— URL 评论统一在 step 9（Draft PR 创建后）发布，确保评论里的 URL 和 Draft PR 一致。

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
```

**注意**：如果父 issue 没有 `## 整体验收标准`，报告中省略 Layer C section。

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

1. **Reopen 失败的子 issue** — 找到验收未通过的子 issue，重新打开并切换 label 为 `harness:implementing`
2. **发布失败反馈 comment** — 在该子 issue 上说明哪些验收标准没通过、为什么没通过，让 Generator 能直接修复

```bash
# 重新打开失败的子 issue（以 #91 为例）
gh issue reopen $CHILD_ISSUE --repo $REPO
gh issue edit $CHILD_ISSUE --repo $REPO --remove-label harness:done --add-label harness:implementing
gh issue comment $CHILD_ISSUE --repo $REPO --body '验收反馈：...'
```

这确保 Orchestration 下一轮能看到未关闭的子 issue 并派发 Generator 重试。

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
