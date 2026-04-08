# ClawHarness v2 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rebuild ClawHarness as a Claude Code plugin with 4 skills (orchestration, planner, generator, evaluator) driven by `patrol.sh`, using GitHub Issues as the sole state source.

**Architecture:** Two-phase shell dispatch — Phase 1 runs orchestration (opus) to read GitHub Issues and produce `dispatch-queue.json`; Phase 2 loops queue entries and spawns `claude -p` per skill. Engine modules (rule_loader, rule_executor, validator, github_client, models) provide Python utilities invoked by skills via `python3 -c` or `python3 -m`.

**Tech Stack:** Python 3.12+, pytest, ruff, `gh` CLI, bash, Claude Code plugin system (`claude -p`)

---

## File Structure

### Create

| File | Responsibility |
|------|---------------|
| `.claude-plugin/plugin.json` | Plugin manifest |
| `skills/orchestration/SKILL.md` | Orchestration skill — reads issues, produces dispatch queue |
| `skills/planner/SKILL.md` | Planner skill — decomposes issues into sub-issues or inline plans |
| `skills/generator/SKILL.md` | Generator skill — TDD implementation in worktree |
| `skills/evaluator/SKILL.md` | Evaluator skill — two-layer validation pipeline |
| `scripts/patrol.sh` | OpenClaw entry point — two-phase dispatch |
| `engine/github_client.py` | gh CLI wrapper with child issue CRUD + harness:meta parsing |
| `engine/models.py` | Rule data models only (RuleDefinition, RuleResult, ValidationReport) |
| `tests/test_github_client.py` | Tests for github_client |
| `tests/test_models.py` | Tests for models |
| `tests/test_rule_loader.py` | Tests for rule_loader |
| `tests/test_rule_executor.py` | Tests for rule_executor |
| `tests/test_validator.py` | Tests for validator |

### Keep (rewrite in place)

| File | What changes |
|------|-------------|
| `engine/rule_loader.py` | Keep YAML loading logic, remove old model dependencies |
| `engine/rule_executor.py` | Keep command/grep/llm executors, use new models |
| `engine/validator.py` | Keep L1→L2→L3 pipeline, output markdown report |
| `rules/` | Keep all YAML rules, `_template.yaml`, `_schema.yaml` |

### Delete

| File/Dir | Reason |
|----------|--------|
| `engine/planner_agent.py` | Replaced by planner skill |
| `engine/coder_agent.py` | Replaced by generator skill |
| `engine/dispatcher.py` | Replaced by orchestration skill |
| `engine/router.py` | Routing logic moved to orchestration |
| `engine/notifier.py` | Notifications via issue comments |
| `engine/feishu_notifier.py` | Same |
| `engine/executor.py` | Execution logic in skills |
| `cli/` (entire dir) | Replaced by skills + patrol.sh |
| `prompts/` (entire dir) | Merged into SKILL.md files |
| `skills/harness-dispatcher/` | Old skill, replaced |
| `docs/ARCHITECTURE.md` | Replaced by design.html |
| `docs/INSTALL.md` | Replaced |
| `docs/SETUP.md` | Replaced |
| `docs/README.md` | Replaced |
| `docs/RULES.md` (if exists) | Content in design.html |
| `install.sh` | No longer needed |
| `requirements.txt` | Using pyproject.toml |
| `clawharness.egg-info/` | Build artifact |
| `tests/test_cli_init.py` | CLI removed |
| `tests/test_coder_agent.py` | Module removed |
| `tests/test_dispatcher.py` | Module removed |
| `tests/test_executor.py` | Module removed |
| `tests/test_feishu_notifier.py` | Module removed |
| `tests/test_patrol.py` | Old patrol removed |
| `tests/test_planner_agent.py` | Module removed |
| `tests/test_router.py` | Module removed |
| `tests/integration/` | Will rewrite |

---

### Task 1: Clean Up Old Code

Delete all files that are being replaced. This gives us a clean slate.

**Files:**
- Delete: `engine/planner_agent.py`, `engine/coder_agent.py`, `engine/dispatcher.py`, `engine/router.py`, `engine/notifier.py`, `engine/feishu_notifier.py`, `engine/executor.py`
- Delete: `cli/` (entire directory)
- Delete: `prompts/` (entire directory)
- Delete: `skills/harness-dispatcher/` (entire directory)
- Delete: `docs/ARCHITECTURE.md`, `docs/INSTALL.md`, `docs/SETUP.md`, `docs/README.md`
- Delete: `install.sh`, `requirements.txt`, `clawharness.egg-info/`
- Delete: `tests/test_cli_init.py`, `tests/test_coder_agent.py`, `tests/test_dispatcher.py`, `tests/test_executor.py`, `tests/test_feishu_notifier.py`, `tests/test_patrol.py`, `tests/test_planner_agent.py`, `tests/test_router.py`, `tests/test_github_client.py`, `tests/integration/`

- [ ] **Step 1: Delete obsolete engine modules**

```bash
rm -f engine/planner_agent.py engine/coder_agent.py engine/dispatcher.py \
     engine/router.py engine/notifier.py engine/feishu_notifier.py engine/executor.py
```

- [ ] **Step 2: Delete CLI directory**

```bash
rm -rf cli/
```

- [ ] **Step 3: Delete prompts, old skills, old docs, install artifacts**

```bash
rm -rf prompts/ skills/harness-dispatcher/ clawharness.egg-info/
rm -f docs/ARCHITECTURE.md docs/INSTALL.md docs/SETUP.md docs/README.md
rm -f install.sh requirements.txt
```

- [ ] **Step 4: Delete obsolete tests**

```bash
rm -f tests/test_cli_init.py tests/test_coder_agent.py tests/test_dispatcher.py \
     tests/test_executor.py tests/test_feishu_notifier.py tests/test_patrol.py \
     tests/test_planner_agent.py tests/test_router.py tests/test_github_client.py
rm -rf tests/integration/
```

- [ ] **Step 5: Clean engine/__init__.py**

Replace `engine/__init__.py` with an empty file (remove any old imports):

```python
```

(Empty file — modules are imported directly where needed.)

- [ ] **Step 6: Verify clean state**

```bash
ls engine/
# Expected: __init__.py  models.py  rule_executor.py  rule_loader.py  validator.py

ls tests/
# Expected: __init__.py  conftest.py  test_models.py  test_rule_executor.py  test_rule_loader.py  test_validator.py
```

- [ ] **Step 7: Commit**

```bash
git add -A
git commit -m "chore: remove obsolete modules replaced by plugin architecture

Delete CLI, dispatcher, router, agents, notifiers, prompts, old skills,
and their tests. Retain engine/{models,rule_loader,rule_executor,validator}.py
and rules/ for rewrite."
```

---

### Task 2: Create Plugin Manifest

**Files:**
- Create: `.claude-plugin/plugin.json`

- [ ] **Step 1: Create plugin.json**

```json
{
  "name": "claw-harness",
  "version": "0.1.0",
  "description": "Automated dev pipeline: GitHub Issue → Plan → Generate → Evaluate → PR",
  "author": { "name": "shuzai" },
  "license": "MIT",
  "skills": ["./skills/"]
}
```

- [ ] **Step 2: Create skill directories**

```bash
mkdir -p skills/orchestration skills/planner skills/generator skills/evaluator
mkdir -p scripts
```

- [ ] **Step 3: Commit**

```bash
git add .claude-plugin/plugin.json
git commit -m "feat: add Claude Code plugin manifest"
```

---

### Task 3: Rewrite engine/models.py

Strip to Rule-related models only. Remove Plan, Progress, Subtask, and all other non-rule models.

**Files:**
- Modify: `engine/models.py`
- Test: `tests/test_models.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_models.py
"""Tests for engine.models — Rule data models."""
from __future__ import annotations

import pytest

from engine.models import RuleDefinition, RuleResult, ValidationReport


class TestRuleDefinition:
    def test_from_dict_command_rule(self) -> None:
        data = {
            "id": "l1-lint",
            "layer": "L1",
            "name": "Lint check",
            "severity": "required",
            "type": "command",
            "enabled": True,
            "command": "ruff check src/",
            "fail_message": "Lint failed",
        }
        rule = RuleDefinition.from_dict(data)
        assert rule.id == "l1-lint"
        assert rule.layer == "L1"
        assert rule.severity == "required"
        assert rule.rule_type == "command"
        assert rule.command == "ruff check src/"
        assert rule.enabled is True

    def test_from_dict_grep_rule(self) -> None:
        data = {
            "id": "l1-no-todo",
            "layer": "L1",
            "name": "No TODOs",
            "severity": "recommended",
            "type": "grep",
            "enabled": True,
            "pattern": "TODO|FIXME",
            "target": "src/",
            "fail_message": "Found TODOs",
        }
        rule = RuleDefinition.from_dict(data)
        assert rule.rule_type == "grep"
        assert rule.pattern == "TODO|FIXME"
        assert rule.target == "src/"

    def test_from_dict_llm_rule(self) -> None:
        data = {
            "id": "l3-security",
            "layer": "L3",
            "name": "Security review",
            "severity": "required",
            "type": "llm",
            "enabled": True,
            "prompt": "Review for security issues.",
            "context": ["CLAUDE.md"],
            "pass_criteria": "No issues",
            "fail_criteria": "Critical vulnerability",
        }
        rule = RuleDefinition.from_dict(data)
        assert rule.rule_type == "llm"
        assert rule.prompt == "Review for security issues."
        assert rule.context == ["CLAUDE.md"]

    def test_from_dict_defaults(self) -> None:
        data = {
            "id": "r1",
            "layer": "L1",
            "name": "Test",
            "severity": "info",
            "type": "command",
        }
        rule = RuleDefinition.from_dict(data)
        assert rule.enabled is True
        assert rule.command is None
        assert rule.fail_message is None

    def test_disabled_rule(self) -> None:
        data = {
            "id": "r1",
            "layer": "L1",
            "name": "Test",
            "severity": "info",
            "type": "command",
            "enabled": False,
        }
        rule = RuleDefinition.from_dict(data)
        assert rule.enabled is False


class TestRuleResult:
    def test_pass_result(self) -> None:
        result = RuleResult(
            rule_id="l1-lint",
            rule_name="Lint check",
            layer="L1",
            severity="required",
            passed=True,
            message="All checks passed",
        )
        assert result.passed is True
        assert result.rule_id == "l1-lint"

    def test_fail_result(self) -> None:
        result = RuleResult(
            rule_id="l1-lint",
            rule_name="Lint check",
            layer="L1",
            severity="required",
            passed=False,
            message="Lint errors found",
            details="line 10: unused import",
        )
        assert result.passed is False
        assert result.details == "line 10: unused import"


class TestValidationReport:
    def test_all_pass(self) -> None:
        results = [
            RuleResult("r1", "R1", "L1", "required", True, "ok"),
            RuleResult("r2", "R2", "L2", "recommended", True, "ok"),
        ]
        report = ValidationReport(results=results)
        assert report.passed is True
        assert report.total == 2
        assert report.failed == 0

    def test_required_fail(self) -> None:
        results = [
            RuleResult("r1", "R1", "L1", "required", False, "fail"),
            RuleResult("r2", "R2", "L2", "recommended", True, "ok"),
        ]
        report = ValidationReport(results=results)
        assert report.passed is False
        assert report.failed == 1

    def test_recommended_fail_still_passes(self) -> None:
        results = [
            RuleResult("r1", "R1", "L1", "required", True, "ok"),
            RuleResult("r2", "R2", "L2", "recommended", False, "warn"),
        ]
        report = ValidationReport(results=results)
        assert report.passed is True
        assert report.warnings == 1

    def test_to_markdown(self) -> None:
        results = [
            RuleResult("r1", "Lint", "L1", "required", True, "ok"),
            RuleResult("r2", "Security", "L3", "required", False, "fail", "details here"),
        ]
        report = ValidationReport(results=results)
        md = report.to_markdown()
        assert "## Validation Report" in md
        assert "FAIL" in md
        assert "PASS" in md
        assert "details here" in md
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python3 -m pytest tests/test_models.py -v`
Expected: FAIL (old models.py has different class shapes)

- [ ] **Step 3: Write implementation**

```python
# engine/models.py
"""Rule data models for ClawHarness validation pipeline."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class RuleDefinition:
    """A single validation rule loaded from YAML."""

    id: str
    layer: str  # L1, L2, L3
    name: str
    severity: str  # required, recommended, info
    rule_type: str  # command, grep, llm
    enabled: bool = True
    # command fields
    command: str | None = None
    pass_pattern: str | None = None
    fail_message: str | None = None
    # grep fields
    pattern: str | None = None
    target: str | None = None
    # llm fields
    prompt: str | None = None
    context: list[str] = field(default_factory=list)
    pass_criteria: str | None = None
    fail_criteria: str | None = None

    @staticmethod
    def from_dict(data: dict[str, Any]) -> RuleDefinition:
        return RuleDefinition(
            id=data["id"],
            layer=data["layer"],
            name=data["name"],
            severity=data["severity"],
            rule_type=data["type"],
            enabled=data.get("enabled", True),
            command=data.get("command"),
            pass_pattern=data.get("pass_pattern"),
            fail_message=data.get("fail_message"),
            pattern=data.get("pattern"),
            target=data.get("target"),
            prompt=data.get("prompt"),
            context=data.get("context", []),
            pass_criteria=data.get("pass_criteria"),
            fail_criteria=data.get("fail_criteria"),
        )


@dataclass(frozen=True)
class RuleResult:
    """Result of executing a single rule."""

    rule_id: str
    rule_name: str
    layer: str
    severity: str
    passed: bool
    message: str
    details: str | None = None


@dataclass
class ValidationReport:
    """Aggregated validation results with markdown rendering."""

    results: list[RuleResult] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return all(
            r.passed for r in self.results if r.severity == "required"
        )

    @property
    def total(self) -> int:
        return len(self.results)

    @property
    def failed(self) -> int:
        return sum(1 for r in self.results if not r.passed)

    @property
    def warnings(self) -> int:
        return sum(
            1 for r in self.results
            if not r.passed and r.severity == "recommended"
        )

    def to_markdown(self) -> str:
        overall = "PASS ✅" if self.passed else "FAIL ❌"
        lines = [
            "## Validation Report",
            "",
            f"**Result: {overall}** — {self.total} rules, {self.failed} failed, {self.warnings} warnings",
            "",
        ]
        for layer in ("L1", "L2", "L3"):
            layer_results = [r for r in self.results if r.layer == layer]
            if not layer_results:
                continue
            lines.append(f"### {layer}")
            lines.append("")
            lines.append("| Rule | Severity | Result | Message |")
            lines.append("|------|----------|--------|---------|")
            for r in layer_results:
                status = "PASS" if r.passed else "FAIL"
                lines.append(f"| {r.rule_name} | {r.severity} | {status} | {r.message} |")
                if r.details and not r.passed:
                    lines.append(f"| | | | {r.details} |")
            lines.append("")
        return "\n".join(lines)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python3 -m pytest tests/test_models.py -v`
Expected: ALL PASS

- [ ] **Step 5: Commit**

```bash
git add engine/models.py tests/test_models.py
git commit -m "feat: rewrite models.py with Rule-only data models"
```

---

### Task 4: Rewrite engine/github_client.py

Move from `cli/github_client.py` to `engine/github_client.py`. Add child issue CRUD and harness:meta comment parsing.

**Files:**
- Create: `engine/github_client.py`
- Test: `tests/test_github_client.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_github_client.py
"""Tests for engine.github_client — gh CLI wrapper."""
from __future__ import annotations

import json
import subprocess
from unittest.mock import patch, MagicMock

import pytest

from engine.github_client import GitHubClient, HarnessMeta


class TestHarnessMeta:
    def test_parse_from_comment(self) -> None:
        body = """Some visible text.

<!-- harness:meta
plan_completed_at: 2026-04-08T10:30:00Z
needs_plan_review: true
generator_attempts: 2
planner_reattempts: 0
evaluator_result: fail
last_fail_reason: "test coverage 72% < 80%"
-->"""
        meta = HarnessMeta.parse(body)
        assert meta.plan_completed_at == "2026-04-08T10:30:00Z"
        assert meta.needs_plan_review is True
        assert meta.generator_attempts == 2
        assert meta.planner_reattempts == 0
        assert meta.evaluator_result == "fail"
        assert meta.last_fail_reason == "test coverage 72% < 80%"

    def test_parse_no_meta(self) -> None:
        body = "Just a regular comment."
        meta = HarnessMeta.parse(body)
        assert meta is None

    def test_parse_partial_fields(self) -> None:
        body = """<!-- harness:meta
plan_completed_at: 2026-04-08T10:30:00Z
needs_plan_review: false
-->"""
        meta = HarnessMeta.parse(body)
        assert meta is not None
        assert meta.needs_plan_review is False
        assert meta.generator_attempts == 0
        assert meta.evaluator_result is None

    def test_render(self) -> None:
        meta = HarnessMeta(
            plan_completed_at="2026-04-08T10:30:00Z",
            needs_plan_review=True,
            generator_attempts=1,
        )
        rendered = meta.render()
        assert "<!-- harness:meta" in rendered
        assert "plan_completed_at: 2026-04-08T10:30:00Z" in rendered
        assert "needs_plan_review: true" in rendered
        assert "-->" in rendered


class TestGitHubClient:
    @patch("engine.github_client.subprocess.run")
    def test_list_harness_issues(self, mock_run: MagicMock) -> None:
        mock_run.return_value = MagicMock(
            returncode=0,
            stdout=json.dumps([
                {"number": 86, "title": "Add search", "labels": [{"name": "harness:new"}]},
                {"number": 87, "title": "Fix bug", "labels": [{"name": "harness:implementing"}]},
            ]),
        )
        client = GitHubClient("owner/repo")
        issues = client.list_harness_issues()
        assert len(issues) == 2
        assert issues[0]["number"] == 86

    @patch("engine.github_client.subprocess.run")
    def test_get_issue(self, mock_run: MagicMock) -> None:
        mock_run.return_value = MagicMock(
            returncode=0,
            stdout=json.dumps({
                "number": 86,
                "title": "Add search",
                "body": "Implement search feature",
                "labels": [{"name": "harness:new"}],
            }),
        )
        client = GitHubClient("owner/repo")
        issue = client.get_issue(86)
        assert issue["title"] == "Add search"

    @patch("engine.github_client.subprocess.run")
    def test_add_label(self, mock_run: MagicMock) -> None:
        mock_run.return_value = MagicMock(returncode=0, stdout="")
        client = GitHubClient("owner/repo")
        client.add_label(86, "harness:planning")
        mock_run.assert_called_once()
        cmd = mock_run.call_args[0][0]
        assert "label" in cmd
        assert "harness:planning" in cmd

    @patch("engine.github_client.subprocess.run")
    def test_remove_label(self, mock_run: MagicMock) -> None:
        mock_run.return_value = MagicMock(returncode=0, stdout="")
        client = GitHubClient("owner/repo")
        client.remove_label(86, "harness:new")
        mock_run.assert_called_once()

    @patch("engine.github_client.subprocess.run")
    def test_transition_label(self, mock_run: MagicMock) -> None:
        mock_run.return_value = MagicMock(returncode=0, stdout="")
        client = GitHubClient("owner/repo")
        client.transition_label(86, from_label="harness:new", to_label="harness:planning")
        assert mock_run.call_count == 2  # remove + add

    @patch("engine.github_client.subprocess.run")
    def test_add_comment(self, mock_run: MagicMock) -> None:
        mock_run.return_value = MagicMock(returncode=0, stdout="")
        client = GitHubClient("owner/repo")
        client.add_comment(86, "Plan completed.")
        cmd = mock_run.call_args[0][0]
        assert "comment" in cmd

    @patch("engine.github_client.subprocess.run")
    def test_list_comments(self, mock_run: MagicMock) -> None:
        mock_run.return_value = MagicMock(
            returncode=0,
            stdout=json.dumps([
                {"body": "comment 1", "createdAt": "2026-04-08T10:00:00Z"},
                {"body": "<!-- harness:meta\ngenerator_attempts: 1\n-->", "createdAt": "2026-04-08T10:30:00Z"},
            ]),
        )
        client = GitHubClient("owner/repo")
        comments = client.list_comments(86)
        assert len(comments) == 2

    @patch("engine.github_client.subprocess.run")
    def test_get_latest_meta(self, mock_run: MagicMock) -> None:
        mock_run.return_value = MagicMock(
            returncode=0,
            stdout=json.dumps([
                {"body": "no meta here", "createdAt": "2026-04-08T09:00:00Z"},
                {"body": "<!-- harness:meta\ngenerator_attempts: 1\n-->", "createdAt": "2026-04-08T10:00:00Z"},
                {"body": "<!-- harness:meta\ngenerator_attempts: 3\n-->", "createdAt": "2026-04-08T11:00:00Z"},
            ]),
        )
        client = GitHubClient("owner/repo")
        meta = client.get_latest_meta(86)
        assert meta is not None
        assert meta.generator_attempts == 3

    @patch("engine.github_client.subprocess.run")
    def test_create_child_issue(self, mock_run: MagicMock) -> None:
        mock_run.return_value = MagicMock(
            returncode=0,
            stdout="https://github.com/owner/repo/issues/91\n",
        )
        client = GitHubClient("owner/repo")
        url = client.create_child_issue(
            parent_number=86,
            title="Subtask: API endpoint",
            body="## Harness Metadata\n- parent: #86",
            labels=["harness:new"],
        )
        assert "91" in url

    @patch("engine.github_client.subprocess.run")
    def test_list_child_issues(self, mock_run: MagicMock) -> None:
        mock_run.return_value = MagicMock(
            returncode=0,
            stdout=json.dumps([
                {"number": 91, "title": "Sub 1", "body": "- parent: #86", "labels": [{"name": "harness:new"}], "state": "open"},
                {"number": 92, "title": "Sub 2", "body": "- parent: #86", "labels": [{"name": "harness:done"}], "state": "closed"},
            ]),
        )
        client = GitHubClient("owner/repo")
        children = client.list_child_issues(86)
        assert len(children) == 2

    @patch("engine.github_client.subprocess.run")
    def test_gh_error_raises(self, mock_run: MagicMock) -> None:
        mock_run.return_value = MagicMock(
            returncode=1,
            stdout="",
            stderr="gh: not found",
        )
        client = GitHubClient("owner/repo")
        with pytest.raises(RuntimeError, match="gh command failed"):
            client.get_issue(86)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python3 -m pytest tests/test_github_client.py -v`
Expected: FAIL (module doesn't exist yet at engine/github_client.py)

- [ ] **Step 3: Write implementation**

```python
# engine/github_client.py
"""GitHub CLI wrapper for ClawHarness.

Wraps `gh` CLI commands for issue management, label transitions,
comment handling, child issue CRUD, and harness:meta parsing.
"""
from __future__ import annotations

import json
import re
import subprocess
from dataclasses import dataclass, field
from typing import Any


@dataclass
class HarnessMeta:
    """Parsed harness:meta comment data."""

    plan_completed_at: str | None = None
    needs_plan_review: bool = False
    generator_attempts: int = 0
    planner_reattempts: int = 0
    evaluator_result: str | None = None
    last_fail_reason: str | None = None
    reason: str | None = None

    _META_PATTERN: re.Pattern[str] = field(
        default=re.compile(
            r"<!--\s*harness:meta\s*\n(.*?)\n\s*-->",
            re.DOTALL,
        ),
        init=False,
        repr=False,
        compare=False,
    )

    @staticmethod
    def parse(text: str) -> HarnessMeta | None:
        """Parse a harness:meta HTML comment from text."""
        match = HarnessMeta._META_PATTERN.search(text)
        if not match:
            return None
        raw = match.group(1)
        fields: dict[str, str] = {}
        for line in raw.strip().splitlines():
            line = line.strip()
            if ":" not in line:
                continue
            key, _, value = line.partition(":")
            fields[key.strip()] = value.strip().strip('"')

        def _bool(v: str) -> bool:
            return v.lower() in ("true", "1", "yes")

        def _int(v: str) -> int:
            try:
                return int(v)
            except (ValueError, TypeError):
                return 0

        def _nullable(v: str) -> str | None:
            return None if v in ("null", "") else v

        return HarnessMeta(
            plan_completed_at=_nullable(fields.get("plan_completed_at", "")),
            needs_plan_review=_bool(fields.get("needs_plan_review", "false")),
            generator_attempts=_int(fields.get("generator_attempts", "0")),
            planner_reattempts=_int(fields.get("planner_reattempts", "0")),
            evaluator_result=_nullable(fields.get("evaluator_result", "")),
            last_fail_reason=_nullable(fields.get("last_fail_reason", "")),
            reason=_nullable(fields.get("reason", "")),
        )

    def render(self) -> str:
        """Render as an HTML comment for posting to GitHub."""
        lines = ["<!-- harness:meta"]
        if self.plan_completed_at:
            lines.append(f"plan_completed_at: {self.plan_completed_at}")
        lines.append(f"needs_plan_review: {'true' if self.needs_plan_review else 'false'}")
        lines.append(f"generator_attempts: {self.generator_attempts}")
        lines.append(f"planner_reattempts: {self.planner_reattempts}")
        result = self.evaluator_result or "null"
        lines.append(f"evaluator_result: {result}")
        if self.last_fail_reason:
            lines.append(f'last_fail_reason: "{self.last_fail_reason}"')
        if self.reason:
            lines.append(f'reason: "{self.reason}"')
        lines.append("-->")
        return "\n".join(lines)


# Use the _META_PATTERN as a module-level compiled regex for HarnessMeta
HarnessMeta._META_PATTERN = re.compile(
    r"<!--\s*harness:meta\s*\n(.*?)\n\s*-->",
    re.DOTALL,
)


class GitHubClient:
    """Wrapper around `gh` CLI for issue operations."""

    def __init__(self, repo: str) -> None:
        self.repo = repo

    def _run(self, args: list[str]) -> str:
        """Run a gh command and return stdout."""
        result = subprocess.run(
            args,
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            raise RuntimeError(
                f"gh command failed (exit {result.returncode}): {result.stderr}"
            )
        return result.stdout

    def list_harness_issues(self) -> list[dict[str, Any]]:
        """List all issues with harness:* labels."""
        out = self._run([
            "gh", "issue", "list",
            "--repo", self.repo,
            "--label", "harness:new,harness:planning,harness:plan-review,"
                       "harness:implementing,harness:validating,"
                       "harness:human-review,harness:blocked",
            "--state", "open",
            "--json", "number,title,labels,body,createdAt,updatedAt",
            "--limit", "100",
        ])
        return json.loads(out) if out.strip() else []

    def get_issue(self, number: int) -> dict[str, Any]:
        """Get a single issue by number."""
        out = self._run([
            "gh", "issue", "view", str(number),
            "--repo", self.repo,
            "--json", "number,title,body,labels,state,comments",
        ])
        return json.loads(out)

    def add_label(self, number: int, label: str) -> None:
        """Add a label to an issue."""
        self._run([
            "gh", "issue", "edit", str(number),
            "--repo", self.repo,
            "--add-label", label,
        ])

    def remove_label(self, number: int, label: str) -> None:
        """Remove a label from an issue."""
        self._run([
            "gh", "issue", "edit", str(number),
            "--repo", self.repo,
            "--remove-label", label,
        ])

    def transition_label(
        self, number: int, *, from_label: str, to_label: str
    ) -> None:
        """Atomically transition from one label to another."""
        self.remove_label(number, from_label)
        self.add_label(number, to_label)

    def add_comment(self, number: int, body: str) -> None:
        """Add a comment to an issue."""
        self._run([
            "gh", "issue", "comment", str(number),
            "--repo", self.repo,
            "--body", body,
        ])

    def list_comments(self, number: int) -> list[dict[str, Any]]:
        """List all comments on an issue."""
        out = self._run([
            "gh", "api",
            f"repos/{self.repo}/issues/{number}/comments",
            "--jq", ".",
        ])
        return json.loads(out) if out.strip() else []

    def get_latest_meta(self, number: int) -> HarnessMeta | None:
        """Find and parse the latest harness:meta comment on an issue."""
        comments = self.list_comments(number)
        latest: HarnessMeta | None = None
        for comment in comments:
            meta = HarnessMeta.parse(comment.get("body", ""))
            if meta is not None:
                latest = meta
        return latest

    def create_child_issue(
        self,
        parent_number: int,
        title: str,
        body: str,
        labels: list[str] | None = None,
    ) -> str:
        """Create a child issue linked to a parent. Returns issue URL."""
        args = [
            "gh", "issue", "create",
            "--repo", self.repo,
            "--title", title,
            "--body", body,
        ]
        for label in labels or []:
            args.extend(["--label", label])
        return self._run(args).strip()

    def list_child_issues(self, parent_number: int) -> list[dict[str, Any]]:
        """List child issues by searching for '- parent: #N' in body."""
        out = self._run([
            "gh", "issue", "list",
            "--repo", self.repo,
            "--search", f"parent: #{parent_number} in:body",
            "--state", "all",
            "--json", "number,title,body,labels,state",
            "--limit", "50",
        ])
        issues = json.loads(out) if out.strip() else []
        return [
            i for i in issues
            if f"- parent: #{parent_number}" in (i.get("body") or "")
        ]

    def close_issue(self, number: int) -> None:
        """Close an issue."""
        self._run([
            "gh", "issue", "close", str(number),
            "--repo", self.repo,
        ])
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python3 -m pytest tests/test_github_client.py -v`
Expected: ALL PASS

- [ ] **Step 5: Commit**

```bash
git add engine/github_client.py tests/test_github_client.py
git commit -m "feat: add github_client with child issue CRUD and harness:meta parsing"
```

---

### Task 5: Rewrite engine/rule_loader.py

Keep the YAML loading + dedup + layer sorting design. Use new `RuleDefinition` model.

**Files:**
- Modify: `engine/rule_loader.py`
- Test: `tests/test_rule_loader.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_rule_loader.py
"""Tests for engine.rule_loader — YAML rule loading."""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest

from engine.rule_loader import load_rules, load_rules_from_dirs


@pytest.fixture
def rules_dir(tmp_path: Path) -> Path:
    """Create a temp rules directory with sample rules."""
    l1 = tmp_path / "L1"
    l1.mkdir()
    (l1 / "lint.yaml").write_text(
        "id: l1-lint\n"
        "layer: L1\n"
        "name: Lint check\n"
        "severity: required\n"
        "type: command\n"
        "enabled: true\n"
        "command: ruff check src/\n"
        "fail_message: Lint failed\n"
    )
    l3 = tmp_path / "L3"
    l3.mkdir()
    (l3 / "security.yaml").write_text(
        "id: l3-security\n"
        "layer: L3\n"
        "name: Security review\n"
        "severity: required\n"
        "type: llm\n"
        "enabled: true\n"
        "prompt: Review for security issues.\n"
        "pass_criteria: No issues\n"
        "fail_criteria: Critical vulnerability\n"
    )
    (l1 / "disabled.yaml").write_text(
        "id: l1-disabled\n"
        "layer: L1\n"
        "name: Disabled rule\n"
        "severity: info\n"
        "type: command\n"
        "enabled: false\n"
        "command: echo disabled\n"
    )
    return tmp_path


def test_load_rules(rules_dir: Path) -> None:
    rules = load_rules(str(rules_dir))
    # Should skip disabled, return 2 enabled rules
    assert len(rules) == 2
    ids = [r.id for r in rules]
    assert "l1-lint" in ids
    assert "l3-security" in ids
    assert "l1-disabled" not in ids


def test_load_rules_sorted_by_layer(rules_dir: Path) -> None:
    rules = load_rules(str(rules_dir))
    layers = [r.layer for r in rules]
    assert layers == sorted(layers)


def test_load_rules_empty_dir(tmp_path: Path) -> None:
    rules = load_rules(str(tmp_path))
    assert rules == []


def test_load_rules_skips_non_yaml(rules_dir: Path) -> None:
    (rules_dir / "readme.txt").write_text("not a rule")
    rules = load_rules(str(rules_dir))
    assert len(rules) == 2


def test_load_rules_skips_underscore_files(rules_dir: Path) -> None:
    (rules_dir / "_template.yaml").write_text(
        "id: template\nlayer: L1\nname: Template\nseverity: info\ntype: command\n"
    )
    rules = load_rules(str(rules_dir))
    assert all(r.id != "template" for r in rules)


def test_load_rules_dedup(rules_dir: Path) -> None:
    # Add a duplicate rule in another subdir
    l2 = rules_dir / "L2"
    l2.mkdir()
    (l2 / "lint-dup.yaml").write_text(
        "id: l1-lint\n"  # same id as L1/lint.yaml
        "layer: L2\n"
        "name: Lint dup\n"
        "severity: required\n"
        "type: command\n"
        "enabled: true\n"
        "command: ruff check src/\n"
    )
    rules = load_rules(str(rules_dir))
    lint_rules = [r for r in rules if r.id == "l1-lint"]
    assert len(lint_rules) == 1


def test_load_rules_from_dirs(rules_dir: Path, tmp_path: Path) -> None:
    extra = tmp_path / "extra"
    extra.mkdir()
    (extra / "custom.yaml").write_text(
        "id: custom-1\n"
        "layer: L1\n"
        "name: Custom\n"
        "severity: info\n"
        "type: command\n"
        "enabled: true\n"
        "command: echo ok\n"
    )
    rules = load_rules_from_dirs([str(rules_dir), str(extra)])
    ids = [r.id for r in rules]
    assert "l1-lint" in ids
    assert "custom-1" in ids
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python3 -m pytest tests/test_rule_loader.py -v`
Expected: FAIL (old imports / old model shape)

- [ ] **Step 3: Write implementation**

```python
# engine/rule_loader.py
"""YAML rule loader for ClawHarness validation pipeline.

Loads rule definitions from one or more directories, deduplicates by ID,
filters disabled rules, and sorts by layer (L1 → L2 → L3).
"""
from __future__ import annotations

from pathlib import Path

import yaml

from engine.models import RuleDefinition

_LAYER_ORDER = {"L1": 0, "L2": 1, "L3": 2}


def load_rules(rules_dir: str) -> list[RuleDefinition]:
    """Load all enabled rules from a directory, recursively.

    Skips files starting with '_' (templates, schemas).
    Deduplicates by rule ID (first occurrence wins).
    Returns rules sorted by layer.
    """
    path = Path(rules_dir)
    if not path.is_dir():
        return []

    seen_ids: set[str] = set()
    rules: list[RuleDefinition] = []

    for yaml_file in sorted(path.rglob("*.yaml")):
        if yaml_file.name.startswith("_"):
            continue
        try:
            data = yaml.safe_load(yaml_file.read_text())
        except yaml.YAMLError:
            continue
        if not isinstance(data, dict) or "id" not in data:
            continue
        if data["id"] in seen_ids:
            continue
        seen_ids.add(data["id"])
        rule = RuleDefinition.from_dict(data)
        if not rule.enabled:
            continue
        rules.append(rule)

    rules.sort(key=lambda r: _LAYER_ORDER.get(r.layer, 99))
    return rules


def load_rules_from_dirs(dirs: list[str]) -> list[RuleDefinition]:
    """Load and merge rules from multiple directories."""
    seen_ids: set[str] = set()
    all_rules: list[RuleDefinition] = []
    for d in dirs:
        for rule in load_rules(d):
            if rule.id not in seen_ids:
                seen_ids.add(rule.id)
                all_rules.append(rule)
    all_rules.sort(key=lambda r: _LAYER_ORDER.get(r.layer, 99))
    return all_rules
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python3 -m pytest tests/test_rule_loader.py -v`
Expected: ALL PASS

- [ ] **Step 5: Commit**

```bash
git add engine/rule_loader.py tests/test_rule_loader.py
git commit -m "feat: rewrite rule_loader with dedup, layer sorting, underscore skip"
```

---

### Task 6: Rewrite engine/rule_executor.py

Keep command/grep/llm executor design. Use new models.

**Files:**
- Modify: `engine/rule_executor.py`
- Test: `tests/test_rule_executor.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_rule_executor.py
"""Tests for engine.rule_executor — command/grep/llm rule execution."""
from __future__ import annotations

import subprocess
from unittest.mock import patch, MagicMock

import pytest

from engine.models import RuleDefinition, RuleResult
from engine.rule_executor import execute_rule


def _make_rule(**overrides: object) -> RuleDefinition:
    defaults = {
        "id": "test",
        "layer": "L1",
        "name": "Test Rule",
        "severity": "required",
        "type": "command",
        "enabled": True,
    }
    defaults.update(overrides)
    return RuleDefinition.from_dict(defaults)


class TestCommandExecutor:
    @patch("engine.rule_executor.subprocess.run")
    def test_command_pass(self, mock_run: MagicMock) -> None:
        mock_run.return_value = MagicMock(returncode=0, stdout="ok\n", stderr="")
        rule = _make_rule(command="ruff check src/")
        result = execute_rule(rule)
        assert result.passed is True

    @patch("engine.rule_executor.subprocess.run")
    def test_command_fail(self, mock_run: MagicMock) -> None:
        mock_run.return_value = MagicMock(
            returncode=1, stdout="error\n", stderr="failed"
        )
        rule = _make_rule(command="ruff check src/", fail_message="Lint failed")
        result = execute_rule(rule)
        assert result.passed is False
        assert "Lint failed" in result.message

    @patch("engine.rule_executor.subprocess.run")
    def test_command_with_pass_pattern(self, mock_run: MagicMock) -> None:
        mock_run.return_value = MagicMock(
            returncode=0, stdout="Coverage: 85%\n", stderr=""
        )
        rule = _make_rule(
            command="pytest --cov",
            pass_pattern=r"Coverage: \d+%",
        )
        result = execute_rule(rule)
        assert result.passed is True

    @patch("engine.rule_executor.subprocess.run")
    def test_command_pass_pattern_no_match(self, mock_run: MagicMock) -> None:
        mock_run.return_value = MagicMock(
            returncode=0, stdout="no coverage info\n", stderr=""
        )
        rule = _make_rule(
            command="pytest --cov",
            pass_pattern=r"Coverage: \d+%",
            fail_message="Coverage pattern not found",
        )
        result = execute_rule(rule)
        assert result.passed is False

    @patch("engine.rule_executor.subprocess.run")
    def test_command_timeout(self, mock_run: MagicMock) -> None:
        mock_run.side_effect = subprocess.TimeoutExpired(cmd="test", timeout=300)
        rule = _make_rule(command="slow-command")
        result = execute_rule(rule)
        assert result.passed is False
        assert "timeout" in result.message.lower()


class TestGrepExecutor:
    @patch("engine.rule_executor.subprocess.run")
    def test_grep_no_match_passes(self, mock_run: MagicMock) -> None:
        mock_run.return_value = MagicMock(returncode=1, stdout="", stderr="")
        rule = _make_rule(
            type="grep",
            pattern="TODO|FIXME",
            target="src/",
            fail_message="Found prohibited patterns",
        )
        result = execute_rule(rule)
        assert result.passed is True

    @patch("engine.rule_executor.subprocess.run")
    def test_grep_match_fails(self, mock_run: MagicMock) -> None:
        mock_run.return_value = MagicMock(
            returncode=0, stdout="src/main.py:10: TODO fix this\n", stderr=""
        )
        rule = _make_rule(
            type="grep",
            pattern="TODO|FIXME",
            target="src/",
            fail_message="Found prohibited patterns",
        )
        result = execute_rule(rule)
        assert result.passed is False


class TestLlmExecutor:
    @patch("engine.rule_executor._call_llm")
    def test_llm_pass(self, mock_llm: MagicMock) -> None:
        mock_llm.return_value = "PASS: No security issues found."
        rule = _make_rule(
            type="llm",
            prompt="Review for security issues.",
            pass_criteria="No issues",
            fail_criteria="Critical vulnerability",
        )
        result = execute_rule(rule, diff="+ safe code")
        assert result.passed is True

    @patch("engine.rule_executor._call_llm")
    def test_llm_fail(self, mock_llm: MagicMock) -> None:
        mock_llm.return_value = "FAIL: SQL injection vulnerability found."
        rule = _make_rule(
            type="llm",
            prompt="Review for security issues.",
            pass_criteria="No issues",
            fail_criteria="Critical vulnerability",
        )
        result = execute_rule(rule, diff="+ cursor.execute(f'SELECT * FROM {user_input}')")
        assert result.passed is False
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python3 -m pytest tests/test_rule_executor.py -v`
Expected: FAIL

- [ ] **Step 3: Write implementation**

```python
# engine/rule_executor.py
"""Rule executor for ClawHarness validation pipeline.

Executes command, grep, and llm rules and returns RuleResult.
"""
from __future__ import annotations

import re
import subprocess

from engine.models import RuleDefinition, RuleResult

_TIMEOUT_SECONDS = 300


def execute_rule(
    rule: RuleDefinition,
    *,
    diff: str | None = None,
    cwd: str | None = None,
) -> RuleResult:
    """Execute a single rule and return the result."""
    if rule.rule_type == "command":
        return _execute_command(rule, cwd=cwd)
    elif rule.rule_type == "grep":
        return _execute_grep(rule, cwd=cwd)
    elif rule.rule_type == "llm":
        return _execute_llm(rule, diff=diff)
    else:
        return RuleResult(
            rule_id=rule.id,
            rule_name=rule.name,
            layer=rule.layer,
            severity=rule.severity,
            passed=False,
            message=f"Unknown rule type: {rule.rule_type}",
        )


def _execute_command(rule: RuleDefinition, *, cwd: str | None = None) -> RuleResult:
    """Execute a shell command rule."""
    try:
        result = subprocess.run(
            rule.command,
            shell=True,
            capture_output=True,
            text=True,
            timeout=_TIMEOUT_SECONDS,
            cwd=cwd,
        )
    except subprocess.TimeoutExpired:
        return RuleResult(
            rule_id=rule.id,
            rule_name=rule.name,
            layer=rule.layer,
            severity=rule.severity,
            passed=False,
            message=f"Timeout after {_TIMEOUT_SECONDS}s",
        )

    passed = result.returncode == 0

    if passed and rule.pass_pattern:
        passed = bool(re.search(rule.pass_pattern, result.stdout))

    message = "Passed" if passed else (rule.fail_message or "Failed")
    details = result.stdout.strip() if not passed else None

    return RuleResult(
        rule_id=rule.id,
        rule_name=rule.name,
        layer=rule.layer,
        severity=rule.severity,
        passed=passed,
        message=message,
        details=details,
    )


def _execute_grep(rule: RuleDefinition, *, cwd: str | None = None) -> RuleResult:
    """Execute a grep rule. Match = FAIL (pattern is prohibited)."""
    try:
        result = subprocess.run(
            ["grep", "-rn", "-E", rule.pattern or "", rule.target or "."],
            capture_output=True,
            text=True,
            timeout=_TIMEOUT_SECONDS,
            cwd=cwd,
        )
    except subprocess.TimeoutExpired:
        return RuleResult(
            rule_id=rule.id,
            rule_name=rule.name,
            layer=rule.layer,
            severity=rule.severity,
            passed=False,
            message=f"Timeout after {_TIMEOUT_SECONDS}s",
        )

    found = result.returncode == 0 and result.stdout.strip()
    passed = not found

    return RuleResult(
        rule_id=rule.id,
        rule_name=rule.name,
        layer=rule.layer,
        severity=rule.severity,
        passed=passed,
        message="Passed" if passed else (rule.fail_message or "Prohibited pattern found"),
        details=result.stdout.strip()[:500] if not passed else None,
    )


def _call_llm(prompt: str) -> str:
    """Call Claude via `claude -p` for LLM-based rule evaluation.

    This is a thin wrapper to make testing easy (mock this function).
    """
    result = subprocess.run(
        ["claude", "-p", prompt],
        capture_output=True,
        text=True,
        timeout=600,
    )
    return result.stdout.strip()


def _execute_llm(rule: RuleDefinition, *, diff: str | None = None) -> RuleResult:
    """Execute an LLM rule."""
    full_prompt = (rule.prompt or "") + "\n\n"
    if diff:
        full_prompt += f"## Diff\n```\n{diff[:8000]}\n```\n\n"
    full_prompt += f"Pass criteria: {rule.pass_criteria or 'N/A'}\n"
    full_prompt += f"Fail criteria: {rule.fail_criteria or 'N/A'}\n"
    full_prompt += "\nRespond with PASS or FAIL followed by your reasoning."

    try:
        response = _call_llm(full_prompt)
    except (subprocess.TimeoutExpired, FileNotFoundError) as e:
        return RuleResult(
            rule_id=rule.id,
            rule_name=rule.name,
            layer=rule.layer,
            severity=rule.severity,
            passed=False,
            message=f"LLM execution error: {e}",
        )

    passed = response.upper().startswith("PASS")

    return RuleResult(
        rule_id=rule.id,
        rule_name=rule.name,
        layer=rule.layer,
        severity=rule.severity,
        passed=passed,
        message="Passed" if passed else "Failed",
        details=response[:500] if not passed else None,
    )
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python3 -m pytest tests/test_rule_executor.py -v`
Expected: ALL PASS

- [ ] **Step 5: Commit**

```bash
git add engine/rule_executor.py tests/test_rule_executor.py
git commit -m "feat: rewrite rule_executor with command/grep/llm executors"
```

---

### Task 7: Rewrite engine/validator.py

Keep L1→L2→L3 pipeline + markdown report. Use new models.

**Files:**
- Modify: `engine/validator.py`
- Test: `tests/test_validator.py`

- [ ] **Step 1: Write the failing test**

```python
# tests/test_validator.py
"""Tests for engine.validator — L1→L2→L3 validation pipeline."""
from __future__ import annotations

from unittest.mock import patch, MagicMock, call

import pytest

from engine.models import RuleDefinition, RuleResult, ValidationReport
from engine.validator import validate


def _make_rule(id: str, layer: str, **kw: object) -> RuleDefinition:
    return RuleDefinition.from_dict({
        "id": id,
        "layer": layer,
        "name": f"Rule {id}",
        "severity": kw.get("severity", "required"),
        "type": kw.get("type", "command"),
        "enabled": True,
        **({"command": kw.get("command", "echo ok")} if kw.get("type", "command") == "command" else {}),
        **{k: v for k, v in kw.items() if k not in ("severity", "type", "command")},
    })


class TestValidate:
    @patch("engine.validator.execute_rule")
    def test_all_pass(self, mock_exec: MagicMock) -> None:
        mock_exec.return_value = RuleResult("r1", "R1", "L1", "required", True, "ok")
        rules = [_make_rule("r1", "L1")]
        report = validate(rules)
        assert report.passed is True
        assert report.total == 1

    @patch("engine.validator.execute_rule")
    def test_required_fail_stops_at_layer(self, mock_exec: MagicMock) -> None:
        """When a required L1 rule fails, L2 and L3 should still run but report includes all."""
        def side_effect(rule, **kw):
            if rule.layer == "L1":
                return RuleResult(rule.id, rule.name, "L1", "required", False, "fail")
            return RuleResult(rule.id, rule.name, rule.layer, "required", True, "ok")

        mock_exec.side_effect = side_effect
        rules = [
            _make_rule("r1", "L1"),
            _make_rule("r2", "L2"),
            _make_rule("r3", "L3"),
        ]
        report = validate(rules)
        assert report.passed is False
        assert report.total == 3

    @patch("engine.validator.execute_rule")
    def test_diff_passed_to_llm_rules(self, mock_exec: MagicMock) -> None:
        mock_exec.return_value = RuleResult("r1", "R1", "L3", "required", True, "ok")
        rules = [_make_rule("r1", "L3", type="llm", prompt="check")]
        report = validate(rules, diff="+ new code")
        mock_exec.assert_called_once()
        _, kwargs = mock_exec.call_args
        assert kwargs.get("diff") == "+ new code"

    @patch("engine.validator.execute_rule")
    def test_cwd_passed_through(self, mock_exec: MagicMock) -> None:
        mock_exec.return_value = RuleResult("r1", "R1", "L1", "required", True, "ok")
        rules = [_make_rule("r1", "L1")]
        validate(rules, cwd="/tmp/test")
        _, kwargs = mock_exec.call_args
        assert kwargs.get("cwd") == "/tmp/test"

    @patch("engine.validator.execute_rule")
    def test_report_to_markdown(self, mock_exec: MagicMock) -> None:
        mock_exec.return_value = RuleResult("r1", "R1", "L1", "required", True, "ok")
        rules = [_make_rule("r1", "L1")]
        report = validate(rules)
        md = report.to_markdown()
        assert "## Validation Report" in md
        assert "PASS" in md
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python3 -m pytest tests/test_validator.py -v`
Expected: FAIL

- [ ] **Step 3: Write implementation**

```python
# engine/validator.py
"""Validation pipeline for ClawHarness.

Executes rules layer by layer (L1 → L2 → L3) and produces a
ValidationReport with markdown rendering.
"""
from __future__ import annotations

from engine.models import RuleDefinition, ValidationReport
from engine.rule_executor import execute_rule


def validate(
    rules: list[RuleDefinition],
    *,
    diff: str | None = None,
    cwd: str | None = None,
) -> ValidationReport:
    """Run all rules and return a ValidationReport.

    Rules are executed in layer order (L1 → L2 → L3).
    All layers are always executed regardless of failures.
    """
    results = []
    for rule in rules:
        result = execute_rule(rule, diff=diff, cwd=cwd)
        results.append(result)
    return ValidationReport(results=results)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `python3 -m pytest tests/test_validator.py -v`
Expected: ALL PASS

- [ ] **Step 5: Commit**

```bash
git add engine/validator.py tests/test_validator.py
git commit -m "feat: rewrite validator with L1→L2→L3 pipeline"
```

---

### Task 8: Create Orchestration SKILL.md

**Files:**
- Create: `skills/orchestration/SKILL.md`

- [ ] **Step 1: Write the skill file**

```markdown
---
name: claw-harness:orchestration
description: Reads GitHub Issues with harness:* labels, performs state reconciliation, and outputs dispatch-queue.json
---

# Orchestration Skill

你是 ClawHarness 编排器。你的唯一职责是读取 GitHub Issue 状态，做出调度决策，并输出 `dispatch-queue.json`。

## 输入参数

你会收到以下参数（在 prompt 末尾）：
- `repo`: GitHub 仓库 (owner/repo)
- `project_dir`: 目标项目目录
- `work_dir`: 工作目录（输出 dispatch-queue.json 的位置）

## 执行步骤

### 1. 获取所有 harness issue

```bash
gh issue list --repo $REPO \
  --label "harness:new,harness:planning,harness:plan-review,harness:implementing,harness:validating,harness:human-review,harness:blocked" \
  --state open \
  --json number,title,labels,body,createdAt,updatedAt \
  --limit 100
```

### 2. 对每个 issue 进行状态分析

读取 issue 的 label 和最新的 `<!-- harness:meta -->` comment：

```bash
gh api repos/$REPO/issues/$NUMBER/comments --jq '.'
```

从 comments 中找到最新的 harness:meta 块，解析字段：
- `plan_completed_at`
- `needs_plan_review`
- `generator_attempts`
- `planner_reattempts`
- `evaluator_result`
- `last_fail_reason`

### 3. 状态修复

对每个 issue 检查 label 与实际产物是否一致：

| 观察到的 Label | 预期产物 | 产物存在 + 超过 30 分钟 | 产物不存在 + 超过 30 分钟 |
|---|---|---|---|
| `harness:planning` | Plan comment | 修复 label → `implementing` 或 `plan-review` | 重新派发 planner |
| `harness:implementing` | 子 issue 关闭 / commit | 推进到下一个子 issue 或 → `validating` | 重新派发 generator |
| `harness:validating` | Evaluator 报告 | 根据报告结果切换 | 重新派发 evaluator |

修复时使用 `gh issue edit` 调整 label。

### 4. 决策表

| Label | 动作 | 派发 Skill | 模型 |
|---|---|---|---|
| `harness:new` | 规划 | planner | opus |
| `harness:planning` | 跳过（进行中） | — | — |
| `harness:plan-review` | 跳过（等待人工） | — | — |
| `harness:implementing` | 查找下一个可执行子 issue | planner 或 generator | opus / sonnet |
| `harness:validating` | 验收 | evaluator | sonnet |
| `harness:human-review` | 跳过 | — | — |
| `harness:done` | 跳过 | — | — |
| `harness:blocked` | 跳过 | — | — |

对于 `harness:implementing`：
- 列出子 issue：搜索 body 中包含 `- parent: #N` 的 issue
- 子 issue label 为 `harness:new` → 派发 **planner**（递归规划）
- 子 issue 依赖已满足（depends_on 中的 issue 都已关闭）→ 派发 **generator**
- 所有子 issue 已完成 → 切换父 issue 到 `harness:validating`

### 5. 模型选择

- Planner 始终使用 `opus`
- Generator/Evaluator 默认使用 `sonnet`
- 当 `generator_attempts >= 2` 时升级至 `opus`

### 6. 输出

将决策写入 `$WORK_DIR/dispatch-queue.json`：

```json
[
  {
    "repo": "owner/repo",
    "project_dir": "/path/to/project",
    "issue": 86,
    "action": "plan",
    "skill": "planner",
    "model": "opus"
  }
]
```

如果没有任何 issue 需要处理，写入空数组 `[]`。

## 重要约束

- **不要修改任何代码** — 你只做决策
- **不要执行规划或实现** — 这些是其他 skill 的职责
- **幂等性** — 相同输入产生相同输出
- **状态修复优先** — 在做决策前先修复不一致的状态
```

- [ ] **Step 2: Commit**

```bash
git add skills/orchestration/SKILL.md
git commit -m "feat: add orchestration skill for issue dispatch"
```

---

### Task 9: Create Planner SKILL.md

**Files:**
- Create: `skills/planner/SKILL.md`

- [ ] **Step 1: Write the skill file**

```markdown
---
name: claw-harness:planner
description: Reads a GitHub Issue, decomposes it into sub-issues or inline plan, sets harness:meta
---

# Planner Skill

你是 ClawHarness 规划器。你的职责是读取一个 GitHub Issue，评估其规模，分解为可执行的子任务。

## 输入参数

- `repo`: GitHub 仓库 (owner/repo)
- `issue`: Issue 编号

## 执行步骤

### 1. 读取 Issue

```bash
gh issue view $ISSUE --repo $REPO --json number,title,body,labels
```

### 2. 读取项目上下文

阅读项目的 CLAUDE.md 获取技术栈、架构和开发规范。

### 3. 评估规模

判断标准：
- **小需求**：单一文件修改、简单 bug fix、一轮 TDD 可完成
- **大需求**：涉及多个模块、需要数据库变更、需要 API 设计

### 4A. 小需求 — 内联计划

在 issue 上发布一条 comment，包含执行计划：

```markdown
## 执行计划

### 步骤 1: 写测试
- 文件: `tests/test_xxx.py`
- 测试用例: ...

### 步骤 2: 实现
- 文件: `src/xxx.py`
- 修改内容: ...

### 步骤 3: 验证
- 运行: `python3 -m pytest tests/test_xxx.py -v`
```

然后发布 meta comment 并切换 label：

```bash
gh issue comment $ISSUE --repo $REPO --body '<!-- harness:meta
plan_completed_at: <ISO_TIMESTAMP>
needs_plan_review: false
generator_attempts: 0
planner_reattempts: 0
evaluator_result: null
-->'

gh issue edit $ISSUE --repo $REPO --remove-label harness:new --add-label harness:implementing
```

### 4B. 大需求 — 子 Issue 分解

为每个子任务创建 GitHub Issue：

```bash
gh issue create --repo $REPO --title "Subtask: <描述>" --label harness:new --body '<body>'
```

子 issue body 格式：

```markdown
## Harness Metadata
- parent: #$ISSUE
- depends_on: [#91, #92]
- executor: claude
- complexity: high | medium | low
- risk: high | medium | low

## 任务描述

<详细描述>

## 验收标准

- [ ] 标准 1
- [ ] 标准 2
- [ ] 测试覆盖率 >= 80%
```

在父 issue 发布计划摘要：

```markdown
## 规划完成

共分解为 N 个子任务：

| # | 任务 | 依赖 | 复杂度 |
|---|------|------|--------|
| #91 | API 端点 | — | medium |
| #92 | 数据模型 | — | low |
| #93 | 前端组件 | #91, #92 | high |
```

### 5. 决定是否需要人工审批

规则：
- 子 issue 数量 >= 5 → `needs_plan_review: true`
- 涉及数据库 schema 变更 → `needs_plan_review: true`
- 涉及安全相关变更 → `needs_plan_review: true`
- 其他情况 → `needs_plan_review: false`

### 6. 切换 Label

- 小需求：`harness:new` → `harness:implementing`
- 大需求 + 需要审批：`harness:new` → `harness:plan-review`
- 大需求 + 无需审批：`harness:new` → `harness:implementing`

## 重要约束

- **不要写代码** — 你只做规划
- **验收标准必须具体可测** — 不要写模糊的标准
- **子 issue 之间的依赖必须是 DAG** — 不能有循环依赖
- **每个子 issue 必须独立可实现** — 不依赖未定义的接口
```

- [ ] **Step 2: Commit**

```bash
git add skills/planner/SKILL.md
git commit -m "feat: add planner skill for issue decomposition"
```

---

### Task 10: Create Generator SKILL.md

**Files:**
- Create: `skills/generator/SKILL.md`

- [ ] **Step 1: Write the skill file**

```markdown
---
name: claw-harness:generator
description: Reads a sub-issue, implements code via TDD in a git worktree, commits to feature branch
---

# Generator Skill

你是 ClawHarness 代码生成器。你的职责是读取子 issue 的描述和验收标准，在 worktree 中通过 TDD 实现代码。

## 输入参数

- `repo`: GitHub 仓库 (owner/repo)
- `issue`: 子 Issue 编号

## 执行步骤

### 1. 读取子 Issue

```bash
gh issue view $ISSUE --repo $REPO --json number,title,body,labels,comments
```

从 body 中提取：
- `Harness Metadata` 区块（parent、depends_on、executor、complexity、risk）
- `验收标准` 列表
- `任务描述`

如果存在之前 Evaluator 的反馈 comment，也要阅读并据此改进。

### 2. 阅读项目

- 阅读 CLAUDE.md 获取技术栈和开发规范
- 阅读相关源代码文件，理解现有架构
- 如果是重试，阅读之前的 evaluator 反馈

### 3. TDD 实现

严格遵循 TDD 流程：

1. **RED** — 先写失败的测试
2. **GREEN** — 写最少的代码使测试通过
3. **REFACTOR** — 重构代码保持整洁

每完成一个逻辑单元就 commit。

### 4. 验证

确保所有验收标准都已满足：

```bash
python3 -m pytest tests/ -v
ruff check .
```

### 5. Commit 和报告

在特性分支上 commit 所有变更：

```bash
git add -A
git commit -m "feat: <描述>"
```

在子 issue 上发布执行摘要：

```markdown
## 实现完成

### 变更文件
- `src/xxx.py` — 新增/修改了什么
- `tests/test_xxx.py` — 测试覆盖了什么

### 测试结果
- 通过: X 个
- 覆盖率: XX%

### 提交
- `abc1234` feat: ...
```

### 6. 关闭子 Issue

```bash
gh issue close $ISSUE --repo $REPO
```

### 7. 检查父 Issue 状态

检查所有兄弟子 issue 是否已完成：

```bash
gh issue list --repo $REPO --search "parent: #$PARENT in:body" --state all --json number,state
```

如果所有子 issue 都已关闭，切换父 issue：

```bash
gh issue edit $PARENT --repo $REPO --remove-label harness:implementing --add-label harness:validating
```

## 重要约束

- **在 worktree 中工作** — 不要修改主分支
- **遵循 TDD** — 先写测试，再实现
- **频繁 commit** — 每个逻辑单元一个 commit
- **不要修改不相关的文件** — 只做任务要求的事
- **阅读 evaluator 反馈** — 如果是重试，必须解决之前的问题
```

- [ ] **Step 2: Commit**

```bash
git add skills/generator/SKILL.md
git commit -m "feat: add generator skill for TDD code implementation"
```

---

### Task 11: Create Evaluator SKILL.md

**Files:**
- Create: `skills/evaluator/SKILL.md`

- [ ] **Step 1: Write the skill file**

```markdown
---
name: claw-harness:evaluator
description: Runs two-layer validation (project YAML rules + task acceptance criteria) and posts report
---

# Evaluator Skill

你是 ClawHarness 验收器。你的职责是对 Generator 的产出执行两层验证，并发布验收报告。

## 输入参数

- `repo`: GitHub 仓库 (owner/repo)
- `issue`: 父 Issue 编号
- `branch`: 特性分支名称

## 执行步骤

### 1. 获取 Diff

```bash
git diff main...$BRANCH
```

### 2. Layer A — 项目级规则验证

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

### 3. Layer B — 任务级验收标准

对每个子 issue：
1. 读取 body 中的 `验收标准` 列表
2. 结合 diff，逐项判断是否满足
3. 对每个标准给出 PASS/FAIL + 理由

```bash
gh issue list --repo $REPO --search "parent: #$ISSUE in:body" --state all --json number,title,body
```

### 4. 发布验收报告

在父 issue 上发布格式化报告：

```markdown
## 验收报告

**总体结果: PASS ✅ / FAIL ❌**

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

### 5. 发布 Meta Comment

```bash
gh issue comment $ISSUE --repo $REPO --body '<!-- harness:meta
evaluator_result: pass/fail
generator_attempts: N
last_fail_reason: "具体原因"
-->'
```

### 6. 切换 Label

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

- **不要修改代码** — 你只做验收
- **两层规则都要执行** — Layer A 和 Layer B 都不能跳过
- **客观评判** — 基于事实和测试结果，不要主观猜测
- **反馈要具体** — 失败时必须说明具体原因，让 Generator 能修复
```

- [ ] **Step 2: Commit**

```bash
git add skills/evaluator/SKILL.md
git commit -m "feat: add evaluator skill for two-layer validation"
```

---

### Task 12: Create scripts/patrol.sh

**Files:**
- Create: `scripts/patrol.sh`

- [ ] **Step 1: Write the script**

```bash
#!/usr/bin/env bash
set -euo pipefail

# ---- Arguments ----
REPO=""
PROJECT_DIR=""
WORK_DIR=""
HARNESS_DIR="$(cd "$(dirname "$0")/.." && pwd)"

while [[ $# -gt 0 ]]; do
  case $1 in
    --repo)        REPO="$2"; shift 2 ;;
    --project-dir) PROJECT_DIR="$2"; shift 2 ;;
    --work-dir)    WORK_DIR="$2"; shift 2 ;;
    *)             echo "Unknown arg: $1"; exit 1 ;;
  esac
done

[[ -z "$REPO" || -z "$PROJECT_DIR" || -z "$WORK_DIR" ]] && \
  { echo "Usage: patrol.sh --repo OWNER/REPO --project-dir DIR --work-dir DIR"; exit 1; }

mkdir -p "$WORK_DIR/logs" "$WORK_DIR/archive" "$WORK_DIR/worktrees"
TS=$(date +%s)

# ---- Phase 1: Orchestration ----
ORCH_SKILL="$HARNESS_DIR/skills/orchestration/SKILL.md"
ORCH_LOG="$WORK_DIR/logs/orchestration-$TS.log"

echo "[patrol] Phase 1: Orchestration ($(date -u +%Y-%m-%dT%H:%M:%SZ))"

claude -p "$(cat "$ORCH_SKILL")

repo: $REPO
project_dir: $PROJECT_DIR
work_dir: $WORK_DIR" \
  --model opus \
  --output-format stream-json \
  | tee "$ORCH_LOG"

QUEUE="$WORK_DIR/dispatch-queue.json"
if [[ ! -f "$QUEUE" ]] || [[ "$(jq length "$QUEUE" 2>/dev/null)" == "0" ]]; then
  echo "[patrol] No tasks to dispatch"
  exit 0
fi

echo "[patrol] Phase 2: Dispatching $(jq length "$QUEUE") tasks"

# ---- Phase 2: Dispatch ----
jq -c '.[]' "$QUEUE" | while read -r entry; do
  SKILL=$(echo "$entry" | jq -r '.skill')
  ISSUE=$(echo "$entry" | jq -r '.issue')
  MODEL=$(echo "$entry" | jq -r '.model // "sonnet"')
  CHILD=$(echo "$entry" | jq -r '.child_issue // empty')
  BRANCH=$(echo "$entry" | jq -r '.branch // empty')
  SKILL_FILE="$HARNESS_DIR/skills/$SKILL/SKILL.md"
  LOG="$WORK_DIR/logs/$SKILL-${CHILD:-$ISSUE}-$TS.log"

  if [[ ! -f "$SKILL_FILE" ]]; then
    echo "[patrol] ERROR: Skill file not found: $SKILL_FILE"
    continue
  fi

  echo "[patrol] Dispatching $SKILL for issue #${CHILD:-$ISSUE} (model: $MODEL)"

  case $SKILL in
    planner)
      claude -p "$(cat "$SKILL_FILE")

repo: $REPO
issue: $ISSUE" \
        --model "$MODEL" \
        --cwd "$PROJECT_DIR" \
        --output-format stream-json \
        | tee "$LOG" || echo "[patrol] WARNING: planner exited non-zero for #$ISSUE"
      ;;

    generator)
      WT_DIR="$WORK_DIR/worktrees/issue-${CHILD}"
      if [[ ! -d "$WT_DIR" ]]; then
        git -C "$PROJECT_DIR" worktree add "$WT_DIR" "$BRANCH" 2>/dev/null \
          || git -C "$PROJECT_DIR" worktree add -b "$BRANCH" "$WT_DIR"
      fi
      claude -p "$(cat "$SKILL_FILE")

repo: $REPO
issue: ${CHILD:-$ISSUE}" \
        --model "$MODEL" \
        --cwd "$WT_DIR" \
        --output-format stream-json \
        | tee "$LOG" || echo "[patrol] WARNING: generator exited non-zero for #${CHILD:-$ISSUE}"
      ;;

    evaluator)
      WT_DIR="$WORK_DIR/worktrees/issue-${CHILD}"
      CWD="${WT_DIR:-$PROJECT_DIR}"
      [[ ! -d "$CWD" ]] && CWD="$PROJECT_DIR"
      claude -p "$(cat "$SKILL_FILE")

repo: $REPO
issue: $ISSUE
branch: $BRANCH" \
        --model "$MODEL" \
        --cwd "$CWD" \
        --output-format stream-json \
        | tee "$LOG" || echo "[patrol] WARNING: evaluator exited non-zero for #$ISSUE"
      ;;

    *)
      echo "[patrol] ERROR: Unknown skill: $SKILL"
      ;;
  esac
done

# ---- Cleanup ----
mv "$QUEUE" "$WORK_DIR/archive/queue-$TS.json"
echo "[patrol] Round $TS complete ($(date -u +%Y-%m-%dT%H:%M:%SZ))"
```

- [ ] **Step 2: Make executable**

```bash
chmod +x scripts/patrol.sh
```

- [ ] **Step 3: Commit**

```bash
git add scripts/patrol.sh
git commit -m "feat: add patrol.sh two-phase dispatch script"
```

---

### Task 13: Update pyproject.toml and CLAUDE.md

**Files:**
- Modify: `pyproject.toml`
- Modify: `CLAUDE.md`

- [ ] **Step 1: Rewrite pyproject.toml**

```toml
[build-system]
requires = ["setuptools>=68.0"]
build-backend = "setuptools.backends._legacy:_Backend"

[project]
name = "clawharness"
version = "0.1.0"
description = "Automated dev pipeline: GitHub Issue → Plan → Generate → Evaluate → PR"
requires-python = ">=3.12"
license = {text = "MIT"}
authors = [{name = "shuzai"}]
dependencies = [
    "pyyaml>=6.0",
]

[project.optional-dependencies]
dev = [
    "pytest>=8.0",
    "pytest-cov>=5.0",
    "ruff>=0.4",
]

[tool.pytest.ini_options]
testpaths = ["tests"]
pythonpath = ["."]

[tool.ruff]
target-version = "py312"
line-length = 100

[tool.ruff.lint]
select = ["E", "F", "I", "W"]
```

- [ ] **Step 2: Rewrite CLAUDE.md**

```markdown
# ClawHarness — Claude 必读

## 项目定位

ClawHarness 是一个 Claude Code 插件，自动化 GitHub Issue 到 PR 的完整流水线。OpenClaw 做调度中心，GitHub Actions 做 CI/E2E，Claude Code 和 Codex 做实现。

## 架构核心

- **状态机**: Issue label 驱动，7 个状态 (new → planning → plan-review → implementing → validating → human-review → done + blocked)
- **调度**: OpenClaw cron 每 5 分钟触发 patrol.sh，两阶段派发
- **执行**: 4 个独立 Skill（orchestration、planner、generator、evaluator），每个运行在独立 `claude -p` 会话
- **验收**: Layer A（项目级 YAML 规则）+ Layer B（任务级验收标准）
- **容错**: 状态修复机制 + 30 分钟超时检测 + 分层重试

## 目录结构

| 目录 | 职责 |
|------|------|
| `.claude-plugin/` | 插件清单 |
| `skills/` | 4 个 Skill 定义（orchestration、planner、generator、evaluator） |
| `scripts/` | patrol.sh 入口脚本 |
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
6. **每次更新代码后必须执行 /everything-claude-code:update-docs**
7. **设计文档使用 HTML 格式** — 通过 Canvas 画图确保可读性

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
```

- [ ] **Step 3: Commit**

```bash
git add pyproject.toml CLAUDE.md
git commit -m "chore: update pyproject.toml and CLAUDE.md for v2 architecture"
```

---

### Task 14: Verify Full Test Suite and Lint

**Files:**
- All engine/ and tests/

- [ ] **Step 1: Install dependencies**

```bash
pip install -e ".[dev]"
```

- [ ] **Step 2: Run full test suite**

Run: `python3 -m pytest tests/ -v --tb=short`
Expected: ALL PASS

- [ ] **Step 3: Run lint**

Run: `ruff check engine/ tests/`
Expected: No errors

- [ ] **Step 4: Run coverage**

Run: `python3 -m pytest tests/ --cov=engine --cov-report=term-missing`
Expected: >= 80% coverage

- [ ] **Step 5: Fix any issues found**

Address lint errors or test failures.

- [ ] **Step 6: Final commit**

```bash
git add -A
git commit -m "chore: fix lint and ensure test coverage >= 80%"
```

---

### Task 15: Verify Plugin Structure

- [ ] **Step 1: Verify all required files exist**

```bash
ls -la .claude-plugin/plugin.json
ls -la skills/orchestration/SKILL.md
ls -la skills/planner/SKILL.md
ls -la skills/generator/SKILL.md
ls -la skills/evaluator/SKILL.md
ls -la scripts/patrol.sh
ls -la engine/github_client.py
ls -la engine/models.py
ls -la engine/rule_loader.py
ls -la engine/rule_executor.py
ls -la engine/validator.py
```

- [ ] **Step 2: Verify patrol.sh is executable**

```bash
test -x scripts/patrol.sh && echo "OK" || echo "NOT EXECUTABLE"
```

- [ ] **Step 3: Verify plugin.json is valid JSON**

```bash
python3 -c "import json; json.load(open('.claude-plugin/plugin.json')); print('Valid')"
```

- [ ] **Step 4: Verify no old files remain**

```bash
# These should NOT exist:
test ! -d cli/ && echo "cli/ removed" || echo "ERROR: cli/ still exists"
test ! -f engine/dispatcher.py && echo "dispatcher removed" || echo "ERROR"
test ! -f engine/router.py && echo "router removed" || echo "ERROR"
test ! -d prompts/ && echo "prompts/ removed" || echo "ERROR"
test ! -f install.sh && echo "install.sh removed" || echo "ERROR"
```

- [ ] **Step 5: Final verification commit**

```bash
git status
# Should show clean working tree
```
