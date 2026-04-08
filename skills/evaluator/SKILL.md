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

```bash
git diff main...$BRANCH
```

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

### 5. 发布验收报告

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
```

### 6. 发布 Meta Comment

```bash
gh issue comment $ISSUE --repo $REPO --body '<!-- harness:meta
evaluator_result: pass/fail
generator_attempts: N
last_fail_reason: "具体原因"
-->'
```

### 7. 切换 Label

根据结果和重试策略：

| 条件 | 动作 | Label 切换 |
|------|------|-----------|
| 验收通过 | 进入人工审查 | `validating` → `human-review` |
| 失败，generator_attempts < 3 | 重试 Generator | `validating` → `implementing` |
| 失败，generator_attempts >= 3 | 重新规划 | `validating` → `planning` |
| 失败，planner_reattempts >= 1 | 人工介入 | → `blocked` |

当 label 切换为 `implementing`（重试）时，在子 issue 上发布失败反馈 comment，
让下一轮 Generator 知道具体哪些验收标准没通过、为什么没通过。

## 重要约束

- **第一步必须标记开始** — 防止重复派发
- **不要修改代码** — 你只做验收
- **两层规则都要执行** — Layer A 和 Layer B 都不能跳过
- **客观评判** — 基于事实和测试结果，不要主观猜测
- **反馈要具体** — 失败时必须说明具体原因，让 Generator 能修复
