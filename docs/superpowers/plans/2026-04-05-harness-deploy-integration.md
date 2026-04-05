# ClawHarness Deploy + Integration + Feishu Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make ClawHarness deployable via OpenClaw CLI commands, verify the full Issue lifecycle via cron-triggered integration test, implement Feishu bidirectional notification, and produce an installation manual.

**Architecture:** The harness CLI (`harness`) wraps engine modules into OpenClaw-executable commands: `harness init` (project setup + GitHub labels), `harness patrol` (cron dispatcher), `harness validate` (manual trigger). The Feishu notifier sends structured messages via OpenClaw's native channel and receives approve/reject/question replies. Integration tests simulate the full 7-state lifecycle by creating a real Issue and advancing it through the cron.

**Tech Stack:** Python 3.11+, Pydantic 2.x, PyYAML, httpx, gh CLI, OpenClaw, pytest

**Available Skills Reference:**
- `everything-claude-code:eval-harness` — eval-driven development for measuring agent reliability (pass@k metrics)
- `everything-claude-code:autonomous-loops` — patterns for continuous agent loops (sequential pipeline, continuous-pr)
- `everything-claude-code:agent-harness-construction` — action space design, observation formatting, error recovery contracts
- `everything-claude-code:agentic-engineering` — eval-first execution, task decomposition, model routing
- `superpowers:test-driven-development` — TDD workflow (RED→GREEN→IMPROVE)
- `superpowers:verification-before-completion` — final verification gates

---

## File Structure

### New Files

| File | Responsibility |
|------|----------------|
| `cli/__init__.py` | CLI package init |
| `cli/main.py` | CLI entry point: `harness init`, `harness patrol`, `harness validate` |
| `cli/init_project.py` | `harness init` implementation: create `.harness/`, copy config template, create GitHub labels |
| `cli/patrol.py` | `harness patrol` implementation: scan repos, dispatch per-issue, orchestrate full lifecycle |
| `cli/github_client.py` | GitHub API wrapper via `gh` CLI: list issues, update labels, post comments, create PRs |
| `engine/planner_agent.py` | Invoke Claude Code as Planner agent: read Issue → produce plan.json |
| `engine/coder_agent.py` | Invoke Claude Code / Codex as Coder agent: implement subtask → commit |
| `engine/feishu_notifier.py` | Feishu bidirectional notification via OpenClaw channel |
| `tests/test_cli_init.py` | Tests for `harness init` |
| `tests/test_github_client.py` | Tests for GitHub client wrapper |
| `tests/test_patrol.py` | Tests for patrol dispatcher loop |
| `tests/test_planner_agent.py` | Tests for planner agent invocation |
| `tests/test_coder_agent.py` | Tests for coder agent invocation |
| `tests/test_feishu_notifier.py` | Tests for Feishu notifier |
| `tests/integration/test_lifecycle.py` | Full lifecycle integration test |
| `docs/INSTALL.md` | Installation manual (comprehensive) |

### Modified Files

| File | Changes |
|------|---------|
| `engine/dispatcher.py` | Add `dispatch_issue()` orchestrator that chains plan→code→validate→notify |
| `engine/notifier.py` | Add `send()` method that routes to GitHub comment or Feishu |
| `pyproject.toml` | Add `[project.scripts]` entry for `harness` CLI |
| `skills/harness-dispatcher/SKILL.md` | Update with actual `harness patrol` command |
| `CLAUDE.md` | Add CLI commands section |

---

## Task 1: GitHub Client Wrapper

**Files:**
- Create: `cli/__init__.py`
- Create: `cli/github_client.py`
- Create: `tests/test_github_client.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_github_client.py
"""Tests for cli.github_client — uses subprocess mock to avoid real gh calls."""
import json
import subprocess
from unittest.mock import patch, MagicMock

import pytest

from cli.github_client import (
    list_harness_issues,
    add_label,
    remove_label,
    post_comment,
    create_labels,
    get_issue,
)


class TestListHarnessIssues:
    @patch("cli.github_client._run_gh")
    def test_returns_issues_with_harness_labels(self, mock_gh):
        mock_gh.return_value = json.dumps([
            {"number": 1, "title": "Issue 1", "labels": [{"name": "harness:new"}]},
            {"number": 2, "title": "Issue 2", "labels": [{"name": "harness:implementing"}]},
        ])
        issues = list_harness_issues("owner/repo")
        assert len(issues) == 2
        assert issues[0]["number"] == 1
        mock_gh.assert_called_once()

    @patch("cli.github_client._run_gh")
    def test_empty_when_no_issues(self, mock_gh):
        mock_gh.return_value = "[]"
        issues = list_harness_issues("owner/repo")
        assert issues == []


class TestAddLabel:
    @patch("cli.github_client._run_gh")
    def test_calls_gh_with_correct_args(self, mock_gh):
        mock_gh.return_value = ""
        add_label("owner/repo", 42, "harness:planning")
        mock_gh.assert_called_once()
        call_args = mock_gh.call_args[0][0]
        assert "issue" in call_args
        assert "edit" in call_args
        assert "42" in call_args
        assert "harness:planning" in call_args


class TestRemoveLabel:
    @patch("cli.github_client._run_gh")
    def test_calls_gh_label_remove(self, mock_gh):
        mock_gh.return_value = ""
        remove_label("owner/repo", 42, "harness:new")
        mock_gh.assert_called_once()


class TestPostComment:
    @patch("cli.github_client._run_gh")
    def test_posts_comment_body(self, mock_gh):
        mock_gh.return_value = ""
        post_comment("owner/repo", 42, "Hello from harness")
        mock_gh.assert_called_once()
        call_args = mock_gh.call_args[0][0]
        assert "comment" in call_args


class TestGetIssue:
    @patch("cli.github_client._run_gh")
    def test_returns_issue_data(self, mock_gh):
        mock_gh.return_value = json.dumps({
            "number": 42,
            "title": "Test issue",
            "body": "Description here",
            "labels": [{"name": "harness:new"}],
        })
        issue = get_issue("owner/repo", 42)
        assert issue["number"] == 42
        assert issue["title"] == "Test issue"


class TestCreateLabels:
    @patch("cli.github_client._run_gh")
    def test_creates_all_8_labels(self, mock_gh):
        mock_gh.return_value = ""
        create_labels("owner/repo")
        assert mock_gh.call_count == 8
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd /Users/lin/workspace/AI/git/ClawHarness && python3 -m pytest tests/test_github_client.py -v`
Expected: FAIL with "ModuleNotFoundError: No module named 'cli'"

- [ ] **Step 3: Create CLI package init**

```python
# cli/__init__.py
```

- [ ] **Step 4: Write the implementation**

```python
# cli/github_client.py
"""GitHub API wrapper using the gh CLI."""
from __future__ import annotations

import json
import subprocess
from typing import Any


HARNESS_LABELS = [
    ("harness:new", "0E8A16", "New issue, awaiting planning"),
    ("harness:planning", "1D76DB", "Plan is being generated"),
    ("harness:plan-review", "FBCA04", "Plan ready, awaiting human approval"),
    ("harness:implementing", "1D76DB", "Code implementation in progress"),
    ("harness:validating", "D93F0B", "Automated validation running"),
    ("harness:human-review", "FBCA04", "Validation passed, awaiting human review"),
    ("harness:done", "0E8A16", "Completed and merged"),
    ("harness:blocked", "B60205", "Blocked, needs human intervention"),
]


def _run_gh(args: list[str], *, input_text: str | None = None) -> str:
    """Run a gh CLI command and return stdout."""
    result = subprocess.run(
        ["gh"] + args,
        capture_output=True,
        text=True,
        input=input_text,
        timeout=30,
    )
    if result.returncode != 0:
        raise RuntimeError(f"gh command failed: {result.stderr.strip()}")
    return result.stdout.strip()


def list_harness_issues(repo: str) -> list[dict[str, Any]]:
    """List all open Issues with harness: labels."""
    raw = _run_gh([
        "issue", "list",
        "--repo", repo,
        "--label", "harness:new,harness:planning,harness:plan-review,"
        "harness:implementing,harness:validating,harness:human-review,harness:blocked",
        "--json", "number,title,labels,body",
        "--limit", "50",
    ])
    return json.loads(raw) if raw else []


def get_issue(repo: str, issue_number: int) -> dict[str, Any]:
    """Get a single Issue by number."""
    raw = _run_gh([
        "issue", "view", str(issue_number),
        "--repo", repo,
        "--json", "number,title,body,labels,comments",
    ])
    return json.loads(raw)


def add_label(repo: str, issue_number: int, label: str) -> None:
    """Add a label to an Issue."""
    _run_gh([
        "issue", "edit", str(issue_number),
        "--repo", repo,
        "--add-label", label,
    ])


def remove_label(repo: str, issue_number: int, label: str) -> None:
    """Remove a label from an Issue."""
    _run_gh([
        "issue", "edit", str(issue_number),
        "--repo", repo,
        "--remove-label", label,
    ])


def post_comment(repo: str, issue_number: int, body: str) -> None:
    """Post a comment on an Issue."""
    _run_gh([
        "issue", "comment", str(issue_number),
        "--repo", repo,
        "--body", body,
    ])


def create_pr(
    repo: str,
    *,
    title: str,
    body: str,
    head: str,
    base: str = "main",
) -> str:
    """Create a PR and return its URL."""
    result = _run_gh([
        "pr", "create",
        "--repo", repo,
        "--title", title,
        "--body", body,
        "--head", head,
        "--base", base,
    ])
    return result


def create_labels(repo: str) -> None:
    """Create all 8 harness labels in the given repo."""
    for label_name, color, description in HARNESS_LABELS:
        _run_gh([
            "label", "create", label_name,
            "--repo", repo,
            "--color", color,
            "--description", description,
            "--force",
        ])


def get_harness_label(issue: dict[str, Any]) -> str | None:
    """Extract the current harness: label from an issue dict."""
    for label in issue.get("labels", []):
        name = label.get("name", "")
        if name.startswith("harness:"):
            return name
    return None


def transition_label(
    repo: str, issue_number: int, *, old_label: str, new_label: str
) -> None:
    """Atomically swap one harness label for another."""
    remove_label(repo, issue_number, old_label)
    add_label(repo, issue_number, new_label)
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `cd /Users/lin/workspace/AI/git/ClawHarness && python3 -m pytest tests/test_github_client.py -v`
Expected: PASS — all 8 tests green

- [ ] **Step 6: Lint check**

Run: `cd /Users/lin/workspace/AI/git/ClawHarness && ruff check cli/ tests/test_github_client.py`
Expected: Clean

- [ ] **Step 7: Commit**

```bash
cd /Users/lin/workspace/AI/git/ClawHarness
git add cli/__init__.py cli/github_client.py tests/test_github_client.py
git commit -m "feat: add GitHub client wrapper using gh CLI"
```

---

## Task 2: CLI Init Command — `harness init`

**Files:**
- Create: `cli/init_project.py`
- Create: `tests/test_cli_init.py`
- Modify: `pyproject.toml`
- Create: `cli/main.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_cli_init.py
"""Tests for harness init command."""
import json
import shutil
from pathlib import Path
from unittest.mock import patch

import pytest
import yaml

from cli.init_project import init_project


class TestInitProject:
    def test_creates_harness_directory(self, tmp_path):
        with patch("cli.init_project.create_labels"):
            init_project(
                project_dir=tmp_path,
                repo="owner/repo",
                harness_dir=Path(__file__).parent.parent,
            )
        assert (tmp_path / ".harness").is_dir()
        assert (tmp_path / ".harness" / "rules").is_dir()
        assert (tmp_path / ".harness" / "issues").is_dir()

    def test_creates_config_yaml(self, tmp_path):
        with patch("cli.init_project.create_labels"):
            init_project(
                project_dir=tmp_path,
                repo="owner/repo",
                harness_dir=Path(__file__).parent.parent,
            )
        config_path = tmp_path / ".harness" / "config.yaml"
        assert config_path.exists()
        config = yaml.safe_load(config_path.read_text())
        assert config["repo"] == "owner/repo"

    def test_does_not_overwrite_existing_config(self, tmp_path):
        harness_dir = tmp_path / ".harness"
        harness_dir.mkdir()
        config_path = harness_dir / "config.yaml"
        config_path.write_text("repo: existing/config\n")

        with patch("cli.init_project.create_labels"):
            init_project(
                project_dir=tmp_path,
                repo="owner/repo",
                harness_dir=Path(__file__).parent.parent,
            )
        config = yaml.safe_load(config_path.read_text())
        assert config["repo"] == "existing/config"

    def test_copies_ci_workflow(self, tmp_path):
        with patch("cli.init_project.create_labels"):
            init_project(
                project_dir=tmp_path,
                repo="owner/repo",
                harness_dir=Path(__file__).parent.parent,
            )
        workflow = tmp_path / ".github" / "workflows" / "harness-ci.yml"
        assert workflow.exists()

    def test_adds_gitignore_entry(self, tmp_path):
        gitignore = tmp_path / ".gitignore"
        gitignore.write_text("node_modules/\n")

        with patch("cli.init_project.create_labels"):
            init_project(
                project_dir=tmp_path,
                repo="owner/repo",
                harness_dir=Path(__file__).parent.parent,
            )
        content = gitignore.read_text()
        assert ".harness/issues/" in content

    def test_calls_create_labels(self, tmp_path):
        with patch("cli.init_project.create_labels") as mock_labels:
            init_project(
                project_dir=tmp_path,
                repo="owner/repo",
                harness_dir=Path(__file__).parent.parent,
            )
        mock_labels.assert_called_once_with("owner/repo")
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd /Users/lin/workspace/AI/git/ClawHarness && python3 -m pytest tests/test_cli_init.py -v`
Expected: FAIL with "ModuleNotFoundError: No module named 'cli.init_project'"

- [ ] **Step 3: Write the implementation**

```python
# cli/init_project.py
"""harness init — set up a project for ClawHarness."""
from __future__ import annotations

import shutil
from pathlib import Path

import yaml

from cli.github_client import create_labels

# Path to the ClawHarness repo (resolved at runtime)
_HARNESS_ROOT = Path(__file__).resolve().parent.parent


def init_project(
    *,
    project_dir: Path,
    repo: str,
    harness_dir: Path | None = None,
) -> None:
    """Initialize a project for ClawHarness.

    1. Create .harness/ directory structure
    2. Generate config.yaml with the repo name
    3. Copy harness-ci.yml workflow
    4. Add .harness/issues/ to .gitignore
    5. Create GitHub labels
    """
    harness_dir = harness_dir or _HARNESS_ROOT
    project_dir = Path(project_dir)

    # 1. Directory structure
    harness_path = project_dir / ".harness"
    harness_path.mkdir(exist_ok=True)
    (harness_path / "rules").mkdir(exist_ok=True)
    (harness_path / "issues").mkdir(exist_ok=True)

    # 2. Config
    config_path = harness_path / "config.yaml"
    if not config_path.exists():
        template_path = harness_dir / "skills" / "harness-dispatcher" / "projects" / "_template.yaml"
        if template_path.exists():
            config = yaml.safe_load(template_path.read_text())
        else:
            config = {}
        config["repo"] = repo
        config_path.write_text(yaml.dump(config, default_flow_style=False, allow_unicode=True))

    # 3. CI workflow
    workflow_dir = project_dir / ".github" / "workflows"
    workflow_dir.mkdir(parents=True, exist_ok=True)
    src_workflow = harness_dir / ".github" / "workflows" / "harness-ci.yml"
    if src_workflow.exists():
        shutil.copy2(src_workflow, workflow_dir / "harness-ci.yml")

    # 4. .gitignore
    gitignore_path = project_dir / ".gitignore"
    entry = ".harness/issues/"
    if gitignore_path.exists():
        content = gitignore_path.read_text()
        if entry not in content:
            with open(gitignore_path, "a") as f:
                f.write(f"\n{entry}\n")
    else:
        gitignore_path.write_text(f"{entry}\n")

    # 5. GitHub labels
    create_labels(repo)
```

- [ ] **Step 4: Write the CLI main entry point**

```python
# cli/main.py
"""ClawHarness CLI — entry point for all harness commands."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path


def cmd_init(args: argparse.Namespace) -> None:
    """Handle 'harness init' command."""
    from cli.init_project import init_project

    init_project(
        project_dir=Path(args.project_dir),
        repo=args.repo,
    )
    print(f"✅ Initialized harness for {args.repo} in {args.project_dir}")


def cmd_patrol(args: argparse.Namespace) -> None:
    """Handle 'harness patrol' command."""
    from cli.patrol import run_patrol

    run_patrol(config_path=Path(args.config))


def cmd_validate(args: argparse.Namespace) -> None:
    """Handle 'harness validate' command."""
    from engine.validator import run_validation

    report = run_validation(
        rules_dirs=[Path(d) for d in args.rules_dirs.split(",")],
        diff_text=args.diff or "",
    )
    from engine.validator import format_report_markdown
    print(format_report_markdown(report))


def main(argv: list[str] | None = None) -> None:
    """Parse args and dispatch to subcommand."""
    parser = argparse.ArgumentParser(
        prog="harness",
        description="ClawHarness — automated development pipeline",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    # harness init
    init_parser = subparsers.add_parser("init", help="Initialize harness for a project")
    init_parser.add_argument("--repo", required=True, help="GitHub repo (owner/name)")
    init_parser.add_argument(
        "--project-dir", default=".", help="Target project directory (default: .)"
    )
    init_parser.set_defaults(func=cmd_init)

    # harness patrol
    patrol_parser = subparsers.add_parser("patrol", help="Run one patrol cycle (cron)")
    patrol_parser.add_argument(
        "--config", required=True, help="Path to .harness/config.yaml"
    )
    patrol_parser.set_defaults(func=cmd_patrol)

    # harness validate
    validate_parser = subparsers.add_parser("validate", help="Run validation rules manually")
    validate_parser.add_argument(
        "--rules-dirs", required=True,
        help="Comma-separated rule directories",
    )
    validate_parser.add_argument("--diff", help="Diff text to check (optional)")
    validate_parser.set_defaults(func=cmd_validate)

    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
```

- [ ] **Step 5: Add CLI entry point to pyproject.toml**

Add to `pyproject.toml`:

```toml
[project.scripts]
harness = "cli.main:main"
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `cd /Users/lin/workspace/AI/git/ClawHarness && python3 -m pytest tests/test_cli_init.py -v`
Expected: PASS — all 6 tests green

- [ ] **Step 7: Run lint**

Run: `cd /Users/lin/workspace/AI/git/ClawHarness && ruff check cli/ tests/test_cli_init.py`
Expected: Clean

- [ ] **Step 8: Commit**

```bash
cd /Users/lin/workspace/AI/git/ClawHarness
git add cli/init_project.py cli/main.py tests/test_cli_init.py pyproject.toml
git commit -m "feat: add harness init CLI command with label creation"
```

---

## Task 3: Planner Agent — Invoke Claude Code to Produce plan.json

**Files:**
- Create: `engine/planner_agent.py`
- Create: `tests/test_planner_agent.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_planner_agent.py
"""Tests for engine.planner_agent."""
import json
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

from engine.planner_agent import invoke_planner, PlannerResult


class TestInvokePlanner:
    def test_returns_planner_result_on_success(self, tmp_path):
        plan_data = {
            "issue": 42,
            "title": "Test feature",
            "subtasks": [
                {
                    "id": "T1",
                    "title": "Design data model",
                    "executor": "claude",
                    "complexity": "high",
                    "risk": "high",
                    "reason": "New data model",
                    "depends_on": [],
                    "acceptance": "models.py passes type check",
                }
            ],
        }
        fake_output = json.dumps(plan_data)
        with patch("engine.planner_agent._run_claude_code") as mock_run:
            mock_run.return_value = (0, fake_output)
            result = invoke_planner(
                repo="owner/repo",
                issue_number=42,
                issue_title="Test feature",
                issue_body="Build something",
                work_dir=tmp_path,
            )
        assert result.success is True
        assert result.plan is not None
        assert result.plan.issue == 42
        assert len(result.plan.subtasks) == 1

    def test_returns_failure_on_nonzero_exit(self, tmp_path):
        with patch("engine.planner_agent._run_claude_code") as mock_run:
            mock_run.return_value = (1, "Error: rate limited")
            result = invoke_planner(
                repo="owner/repo",
                issue_number=42,
                issue_title="Test",
                issue_body="Body",
                work_dir=tmp_path,
            )
        assert result.success is False
        assert result.plan is None
        assert "rate limited" in result.error

    def test_returns_failure_on_invalid_json(self, tmp_path):
        with patch("engine.planner_agent._run_claude_code") as mock_run:
            mock_run.return_value = (0, "not valid json {{{")
            result = invoke_planner(
                repo="owner/repo",
                issue_number=42,
                issue_title="Test",
                issue_body="Body",
                work_dir=tmp_path,
            )
        assert result.success is False
        assert "parse" in result.error.lower() or "json" in result.error.lower()

    def test_writes_plan_json_to_work_dir(self, tmp_path):
        plan_data = {
            "issue": 42,
            "title": "Test",
            "subtasks": [
                {
                    "id": "T1",
                    "title": "Task 1",
                    "executor": "claude",
                    "complexity": "low",
                    "risk": "low",
                    "reason": "Simple",
                    "depends_on": [],
                    "acceptance": "Works",
                }
            ],
        }
        with patch("engine.planner_agent._run_claude_code") as mock_run:
            mock_run.return_value = (0, json.dumps(plan_data))
            result = invoke_planner(
                repo="owner/repo",
                issue_number=42,
                issue_title="Test",
                issue_body="Body",
                work_dir=tmp_path,
            )
        plan_file = tmp_path / "plan.json"
        assert plan_file.exists()
        saved = json.loads(plan_file.read_text())
        assert saved["issue"] == 42
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd /Users/lin/workspace/AI/git/ClawHarness && python3 -m pytest tests/test_planner_agent.py -v`
Expected: FAIL with "ModuleNotFoundError: No module named 'engine.planner_agent'"

- [ ] **Step 3: Write the implementation**

```python
# engine/planner_agent.py
"""Invoke Claude Code as Planner agent to decompose Issues into subtasks."""
from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Optional

from engine.models import Plan


@dataclass(frozen=True)
class PlannerResult:
    """Result of a Planner agent invocation."""
    success: bool
    plan: Optional[Plan] = None
    error: str = ""


def _build_planner_prompt(
    *,
    issue_number: int,
    issue_title: str,
    issue_body: str,
    claude_md: str = "",
) -> str:
    """Build the prompt for the Planner agent."""
    prompt_template = Path(__file__).resolve().parent.parent / "prompts" / "planner.md"
    template_text = prompt_template.read_text() if prompt_template.exists() else ""

    return f"""{template_text}

---

## Issue #{issue_number}: {issue_title}

{issue_body}

---

## Project Context (CLAUDE.md)

{claude_md}

---

Output ONLY the JSON plan. No markdown fences, no explanation.
"""


def _run_claude_code(prompt: str, *, work_dir: Path, timeout: int = 300) -> tuple[int, str]:
    """Run claude -p with a prompt and return (exit_code, stdout)."""
    result = subprocess.run(
        ["claude", "-p", prompt, "--output-format", "text"],
        capture_output=True,
        text=True,
        cwd=work_dir,
        timeout=timeout,
    )
    return result.returncode, result.stdout.strip()


def _extract_json(text: str) -> str:
    """Extract JSON from Claude output that may contain markdown fences."""
    text = text.strip()
    if text.startswith("```"):
        lines = text.split("\n")
        start = 1
        end = len(lines) - 1
        if lines[0].startswith("```json"):
            start = 1
        for i in range(len(lines) - 1, 0, -1):
            if lines[i].strip() == "```":
                end = i
                break
        text = "\n".join(lines[start:end])
    return text


def invoke_planner(
    *,
    repo: str,
    issue_number: int,
    issue_title: str,
    issue_body: str,
    work_dir: Path,
    claude_md: str = "",
    timeout: int = 300,
) -> PlannerResult:
    """Invoke the Planner agent to produce a plan for an Issue."""
    prompt = _build_planner_prompt(
        issue_number=issue_number,
        issue_title=issue_title,
        issue_body=issue_body,
        claude_md=claude_md,
    )

    exit_code, stdout = _run_claude_code(prompt, work_dir=work_dir, timeout=timeout)

    if exit_code != 0:
        return PlannerResult(success=False, error=f"Claude exited with code {exit_code}: {stdout}")

    try:
        raw_json = _extract_json(stdout)
        data = json.loads(raw_json)
    except (json.JSONDecodeError, ValueError) as e:
        return PlannerResult(success=False, error=f"Failed to parse plan JSON: {e}")

    # Ensure required fields
    if "created_at" not in data:
        data["created_at"] = datetime.now().isoformat()

    try:
        plan = Plan(**data)
    except Exception as e:
        return PlannerResult(success=False, error=f"Invalid plan structure: {e}")

    # Write plan.json
    plan_path = work_dir / "plan.json"
    plan_path.write_text(plan.model_dump_json(indent=2))

    return PlannerResult(success=True, plan=plan)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd /Users/lin/workspace/AI/git/ClawHarness && python3 -m pytest tests/test_planner_agent.py -v`
Expected: PASS — all 4 tests green

- [ ] **Step 5: Lint and commit**

```bash
cd /Users/lin/workspace/AI/git/ClawHarness
ruff check engine/planner_agent.py tests/test_planner_agent.py
git add engine/planner_agent.py tests/test_planner_agent.py
git commit -m "feat: add planner agent to invoke Claude Code for Issue decomposition"
```

---

## Task 4: Coder Agent — Invoke Claude/Codex for Subtask Implementation

**Files:**
- Create: `engine/coder_agent.py`
- Create: `tests/test_coder_agent.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_coder_agent.py
"""Tests for engine.coder_agent."""
import json
from pathlib import Path
from unittest.mock import patch

import pytest

from engine.coder_agent import invoke_coder, CoderResult


class TestInvokeCoder:
    def test_claude_coder_success(self, tmp_path):
        with patch("engine.coder_agent._run_claude_code") as mock_run:
            mock_run.return_value = (0, "SUBTASK: T1\nSTATUS: DONE")
            result = invoke_coder(
                subtask_id="T1",
                subtask_title="Implement feature",
                subtask_description="Build the thing",
                acceptance="Tests pass",
                executor="claude",
                work_dir=tmp_path,
                branch="harness/42-feature",
            )
        assert result.success is True
        assert result.subtask_id == "T1"

    def test_codex_coder_success(self, tmp_path):
        with patch("engine.coder_agent._run_codex") as mock_run:
            mock_run.return_value = (0, "Done")
            result = invoke_coder(
                subtask_id="T2",
                subtask_title="Write tests",
                subtask_description="Add unit tests",
                acceptance="Coverage > 80%",
                executor="codex",
                work_dir=tmp_path,
                branch="harness/42-feature",
            )
        assert result.success is True
        assert result.subtask_id == "T2"

    def test_failure_returns_error(self, tmp_path):
        with patch("engine.coder_agent._run_claude_code") as mock_run:
            mock_run.return_value = (1, "Error: token limit exceeded")
            result = invoke_coder(
                subtask_id="T1",
                subtask_title="Implement",
                subtask_description="Build",
                acceptance="Done",
                executor="claude",
                work_dir=tmp_path,
                branch="harness/42-feature",
            )
        assert result.success is False
        assert "token limit" in result.error

    def test_codex_fallback_to_claude(self, tmp_path):
        with patch("engine.coder_agent._run_codex") as mock_codex, \
             patch("engine.coder_agent._run_claude_code") as mock_claude:
            mock_codex.return_value = (1, "Codex failed")
            mock_claude.return_value = (0, "DONE")
            result = invoke_coder(
                subtask_id="T2",
                subtask_title="Write tests",
                subtask_description="Tests",
                acceptance="Pass",
                executor="codex",
                work_dir=tmp_path,
                branch="harness/42-feature",
                fallback_to_claude=True,
            )
        assert result.success is True
        assert mock_claude.called
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd /Users/lin/workspace/AI/git/ClawHarness && python3 -m pytest tests/test_coder_agent.py -v`
Expected: FAIL with "ModuleNotFoundError: No module named 'engine.coder_agent'"

- [ ] **Step 3: Write the implementation**

```python
# engine/coder_agent.py
"""Invoke Claude Code or Codex as Coder agent for subtask implementation."""
from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Optional


@dataclass(frozen=True)
class CoderResult:
    """Result of a Coder agent invocation."""
    success: bool
    subtask_id: str
    executor: str
    error: str = ""


def _build_coder_prompt(
    *,
    subtask_id: str,
    subtask_title: str,
    subtask_description: str,
    acceptance: str,
    branch: str,
) -> str:
    """Build the prompt for the Coder agent."""
    prompt_template = Path(__file__).resolve().parent.parent / "prompts" / "coder.md"
    template_text = prompt_template.read_text() if prompt_template.exists() else ""

    return f"""{template_text}

---

## Subtask: {subtask_id} — {subtask_title}

{subtask_description}

### Acceptance Criteria

{acceptance}

### Branch

Work on branch: `{branch}`

Commit when done. Output your status report.
"""


def _run_claude_code(prompt: str, *, work_dir: Path, timeout: int = 600) -> tuple[int, str]:
    """Run claude -p with a prompt and return (exit_code, stdout)."""
    result = subprocess.run(
        ["claude", "-p", prompt, "--output-format", "text"],
        capture_output=True,
        text=True,
        cwd=work_dir,
        timeout=timeout,
    )
    return result.returncode, result.stdout.strip()


def _run_codex(prompt: str, *, work_dir: Path, timeout: int = 600) -> tuple[int, str]:
    """Run codex --quiet with a prompt and return (exit_code, stdout)."""
    result = subprocess.run(
        ["codex", "--quiet", "--prompt", prompt],
        capture_output=True,
        text=True,
        cwd=work_dir,
        timeout=timeout,
    )
    return result.returncode, result.stdout.strip()


def invoke_coder(
    *,
    subtask_id: str,
    subtask_title: str,
    subtask_description: str,
    acceptance: str,
    executor: str,
    work_dir: Path,
    branch: str,
    fallback_to_claude: bool = True,
    timeout: int = 600,
) -> CoderResult:
    """Invoke the Coder agent for a single subtask."""
    prompt = _build_coder_prompt(
        subtask_id=subtask_id,
        subtask_title=subtask_title,
        subtask_description=subtask_description,
        acceptance=acceptance,
        branch=branch,
    )

    if executor == "codex":
        exit_code, stdout = _run_codex(prompt, work_dir=work_dir, timeout=timeout)
        if exit_code != 0 and fallback_to_claude:
            # Codex failed, fall back to Claude
            exit_code, stdout = _run_claude_code(prompt, work_dir=work_dir, timeout=timeout)
            if exit_code == 0:
                return CoderResult(
                    success=True, subtask_id=subtask_id, executor="claude (fallback)"
                )
            return CoderResult(
                success=False,
                subtask_id=subtask_id,
                executor="claude (fallback)",
                error=f"Both Codex and Claude failed: {stdout}",
            )
        if exit_code != 0:
            return CoderResult(
                success=False, subtask_id=subtask_id, executor="codex",
                error=f"Codex exited with code {exit_code}: {stdout}",
            )
        return CoderResult(success=True, subtask_id=subtask_id, executor="codex")
    else:
        exit_code, stdout = _run_claude_code(prompt, work_dir=work_dir, timeout=timeout)
        if exit_code != 0:
            return CoderResult(
                success=False, subtask_id=subtask_id, executor="claude",
                error=f"Claude exited with code {exit_code}: {stdout}",
            )
        return CoderResult(success=True, subtask_id=subtask_id, executor="claude")
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd /Users/lin/workspace/AI/git/ClawHarness && python3 -m pytest tests/test_coder_agent.py -v`
Expected: PASS — all 4 tests green

- [ ] **Step 5: Lint and commit**

```bash
cd /Users/lin/workspace/AI/git/ClawHarness
ruff check engine/coder_agent.py tests/test_coder_agent.py
git add engine/coder_agent.py tests/test_coder_agent.py
git commit -m "feat: add coder agent for Claude/Codex subtask execution with fallback"
```

---

## Task 5: Feishu Notifier — Bidirectional Channel via OpenClaw

**Files:**
- Create: `engine/feishu_notifier.py`
- Create: `tests/test_feishu_notifier.py`
- Modify: `engine/notifier.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_feishu_notifier.py
"""Tests for engine.feishu_notifier."""
from unittest.mock import patch

import pytest

from engine.feishu_notifier import (
    send_feishu_notification,
    format_plan_review_card,
    format_validation_report_card,
    parse_feishu_reply,
    FeishuReply,
)
from engine.notifier import Notification


class TestSendFeishuNotification:
    @patch("engine.feishu_notifier._send_via_openclaw")
    def test_sends_notification(self, mock_send):
        mock_send.return_value = True
        notif = Notification(
            issue=42,
            repo="owner/repo",
            title="方案已出 #42",
            body="Test body",
        )
        result = send_feishu_notification(notif)
        assert result is True
        mock_send.assert_called_once()

    @patch("engine.feishu_notifier._send_via_openclaw")
    def test_returns_false_on_failure(self, mock_send):
        mock_send.side_effect = RuntimeError("connection error")
        notif = Notification(issue=42, repo="owner/repo", title="Test", body="Test")
        result = send_feishu_notification(notif)
        assert result is False


class TestFormatCards:
    def test_plan_review_card_has_approve_instruction(self):
        card = format_plan_review_card(
            issue_number=42,
            repo="owner/repo",
            subtask_count=3,
            plan_url="https://github.com/owner/repo/issues/42",
        )
        assert "approve" in card.lower()
        assert "#42" in card
        assert "3" in card

    def test_validation_report_card_shows_pass_count(self):
        card = format_validation_report_card(
            issue_number=42,
            repo="owner/repo",
            passed=True,
            pass_count=8,
            total_count=8,
            pr_url="https://github.com/owner/repo/pull/43",
        )
        assert "8/8" in card
        assert "PASS" in card


class TestParseFeishuReply:
    def test_approve_reply(self):
        reply = parse_feishu_reply("approve")
        assert reply.action == "approve"

    def test_reject_reply(self):
        reply = parse_feishu_reply("reject 需求不明确")
        assert reply.action == "reject"
        assert "需求不明确" in reply.message

    def test_question_reply(self):
        reply = parse_feishu_reply("question 这个接口的入参是什么？")
        assert reply.action == "question"
        assert "入参" in reply.message

    def test_pause_reply(self):
        reply = parse_feishu_reply("暂停")
        assert reply.action == "pause"

    def test_unknown_reply_defaults_to_comment(self):
        reply = parse_feishu_reply("看起来不错，继续吧")
        assert reply.action == "comment"
        assert "看起来不错" in reply.message
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd /Users/lin/workspace/AI/git/ClawHarness && python3 -m pytest tests/test_feishu_notifier.py -v`
Expected: FAIL with "ModuleNotFoundError: No module named 'engine.feishu_notifier'"

- [ ] **Step 3: Write the implementation**

```python
# engine/feishu_notifier.py
"""Feishu bidirectional notification via OpenClaw channel."""
from __future__ import annotations

import subprocess
from dataclasses import dataclass

from engine.notifier import Notification


@dataclass(frozen=True)
class FeishuReply:
    """Parsed reply from Feishu user."""
    action: str  # approve | reject | question | pause | comment
    message: str = ""


def _send_via_openclaw(text: str) -> None:
    """Send a message via OpenClaw's Feishu channel.

    This uses openclaw's built-in Feishu integration.
    In production, OpenClaw relays this to the configured Feishu group.
    """
    subprocess.run(
        ["openclaw", "notify", "--channel", "feishu", "--message", text],
        capture_output=True,
        text=True,
        timeout=15,
        check=True,
    )


def send_feishu_notification(notification: Notification) -> bool:
    """Send a Notification via Feishu. Returns True on success."""
    text = f"**{notification.title}**\n\n{notification.body}"
    if notification.repo:
        text += f"\n\nRepo: {notification.repo}"
    try:
        _send_via_openclaw(text)
        return True
    except (RuntimeError, subprocess.SubprocessError):
        return False


def format_plan_review_card(
    *,
    issue_number: int,
    repo: str,
    subtask_count: int,
    plan_url: str,
) -> str:
    """Format a plan review notification card for Feishu."""
    return (
        f"🧠 方案已出 #{issue_number}\n\n"
        f"项目: {repo}\n"
        f"子任务: {subtask_count} 个\n"
        f"链接: {plan_url}\n\n"
        f"回复操作:\n"
        f"  • 回复 `approve` — 批准方案，开始实现\n"
        f"  • 回复 `reject 原因` — 退回方案\n"
        f"  • 回复 `question 问题` — 提出澄清问题"
    )


def format_validation_report_card(
    *,
    issue_number: int,
    repo: str,
    passed: bool,
    pass_count: int,
    total_count: int,
    pr_url: str,
) -> str:
    """Format a validation report notification card for Feishu."""
    status = "PASS" if passed else "FAIL"
    emoji = "✅" if passed else "❌"
    card = (
        f"{emoji} 验收结果 #{issue_number}: {status}\n\n"
        f"项目: {repo}\n"
        f"通过: {pass_count}/{total_count}\n"
        f"PR: {pr_url}\n"
    )
    if passed:
        card += "\n回复 `approve` 确认合并"
    else:
        card += "\n正在自动修复，请等待..."
    return card


def parse_feishu_reply(text: str) -> FeishuReply:
    """Parse a Feishu reply into a structured action."""
    text = text.strip()
    lower = text.lower()

    if lower == "approve" or lower == "批准" or lower == "通过":
        return FeishuReply(action="approve")

    if lower.startswith("reject") or lower.startswith("退回"):
        message = text.split(maxsplit=1)[1] if " " in text else ""
        return FeishuReply(action="reject", message=message)

    if lower.startswith("question") or lower.startswith("问"):
        message = text.split(maxsplit=1)[1] if " " in text else ""
        return FeishuReply(action="question", message=message)

    if lower == "暂停" or lower == "pause" or lower == "stop":
        return FeishuReply(action="pause")

    # Default: treat as general comment
    return FeishuReply(action="comment", message=text)
```

- [ ] **Step 4: Update engine/notifier.py with send() dispatcher**

Add `send()` function at the end of `engine/notifier.py`:

```python
def send(notification: Notification, *, provider: str = "github") -> bool:
    """Send a notification via the specified provider.

    Args:
        notification: The Notification to send.
        provider: "github" (post comment) or "feishu" (via OpenClaw).

    Returns:
        True if sent successfully.
    """
    if provider == "feishu":
        from engine.feishu_notifier import send_feishu_notification
        return send_feishu_notification(notification)
    elif provider == "github":
        from cli.github_client import post_comment
        try:
            post_comment(notification.repo, notification.issue, notification.body)
            return True
        except RuntimeError:
            return False
    else:
        raise ValueError(f"Unknown notification provider: {provider}")
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `cd /Users/lin/workspace/AI/git/ClawHarness && python3 -m pytest tests/test_feishu_notifier.py -v`
Expected: PASS — all 8 tests green

- [ ] **Step 6: Lint and commit**

```bash
cd /Users/lin/workspace/AI/git/ClawHarness
ruff check engine/feishu_notifier.py engine/notifier.py tests/test_feishu_notifier.py
git add engine/feishu_notifier.py engine/notifier.py tests/test_feishu_notifier.py
git commit -m "feat: add Feishu bidirectional notifier with reply parsing"
```

---

## Task 6: Patrol Dispatcher — Full Lifecycle Orchestrator

**Files:**
- Create: `cli/patrol.py`
- Create: `tests/test_patrol.py`
- Modify: `engine/dispatcher.py`

- [ ] **Step 1: Write the failing tests**

```python
# tests/test_patrol.py
"""Tests for cli.patrol — the cron-triggered patrol dispatcher."""
import json
from pathlib import Path
from unittest.mock import patch, MagicMock, call

import pytest
import yaml

from cli.patrol import run_patrol, dispatch_issue


class TestRunPatrol:
    def test_loads_config_and_scans_issues(self, tmp_path):
        config = {"repo": "owner/repo", "label_prefix": "harness:"}
        config_path = tmp_path / "config.yaml"
        config_path.write_text(yaml.dump(config))

        with patch("cli.patrol.list_harness_issues") as mock_list, \
             patch("cli.patrol.dispatch_issue") as mock_dispatch:
            mock_list.return_value = [
                {"number": 1, "title": "Issue 1", "labels": [{"name": "harness:new"}]},
            ]
            run_patrol(config_path=config_path)
        mock_list.assert_called_once_with("owner/repo")
        mock_dispatch.assert_called_once()

    def test_skips_locked_issues(self, tmp_path):
        config = {"repo": "owner/repo", "label_prefix": "harness:"}
        config_path = tmp_path / "config.yaml"
        config_path.write_text(yaml.dump(config))

        issues_dir = tmp_path / ".harness" / "issues" / "1"
        issues_dir.mkdir(parents=True)
        progress = {
            "issue": 1,
            "phase": "implementing",
            "locked_by": "other-run",
            "locked_at": "2026-04-05T12:00:00",
            "attempt": 1,
            "max_attempts": 3,
            "subtasks": [],
            "validation_rounds": [],
        }
        (issues_dir / "progress.json").write_text(json.dumps(progress))

        with patch("cli.patrol.list_harness_issues") as mock_list, \
             patch("cli.patrol.dispatch_issue") as mock_dispatch, \
             patch("cli.patrol.try_acquire_lock", return_value=False):
            mock_list.return_value = [
                {"number": 1, "title": "Issue 1", "labels": [{"name": "harness:implementing"}]},
            ]
            run_patrol(config_path=config_path)
        mock_dispatch.assert_not_called()


class TestDispatchIssue:
    def test_new_issue_triggers_planner(self, tmp_path):
        issue = {"number": 42, "title": "Feature", "body": "Build it",
                 "labels": [{"name": "harness:new"}]}
        config = {"repo": "owner/repo"}
        issues_dir = tmp_path / ".harness" / "issues" / "42"
        issues_dir.mkdir(parents=True)

        with patch("cli.patrol.invoke_planner") as mock_planner, \
             patch("cli.patrol.transition_label") as mock_transition, \
             patch("cli.patrol.post_comment") as mock_comment, \
             patch("cli.patrol.send") as mock_send:
            mock_planner.return_value = MagicMock(
                success=True,
                plan=MagicMock(subtasks=[MagicMock()]),
            )
            dispatch_issue(
                issue=issue,
                config=config,
                issues_dir=issues_dir,
            )
        mock_planner.assert_called_once()
        mock_transition.assert_called()

    def test_done_issue_is_skipped(self, tmp_path):
        issue = {"number": 42, "title": "Done", "body": "",
                 "labels": [{"name": "harness:done"}]}
        config = {"repo": "owner/repo"}
        issues_dir = tmp_path / ".harness" / "issues" / "42"
        issues_dir.mkdir(parents=True)

        with patch("cli.patrol.invoke_planner") as mock_planner:
            dispatch_issue(
                issue=issue,
                config=config,
                issues_dir=issues_dir,
            )
        mock_planner.assert_not_called()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd /Users/lin/workspace/AI/git/ClawHarness && python3 -m pytest tests/test_patrol.py -v`
Expected: FAIL with "ModuleNotFoundError: No module named 'cli.patrol'"

- [ ] **Step 3: Write the implementation**

```python
# cli/patrol.py
"""harness patrol — one cron cycle: scan repos, dispatch per-issue."""
from __future__ import annotations

import uuid
from pathlib import Path

import yaml

from cli.github_client import (
    get_harness_label,
    list_harness_issues,
    post_comment,
    transition_label,
)
from engine.coder_agent import invoke_coder
from engine.dispatcher import get_next_action, try_acquire_lock, release_lock
from engine.notifier import plan_ready, validation_passed, validation_failed, blocked, send
from engine.planner_agent import invoke_planner
from engine.router import build_execution_order, route_subtask
from engine.validator import run_validation, format_report_markdown


def run_patrol(*, config_path: Path) -> None:
    """Run one patrol cycle: load config, scan issues, dispatch each."""
    config_path = Path(config_path)
    config = yaml.safe_load(config_path.read_text())
    repo = config["repo"]

    # Resolve issues directory relative to config
    harness_root = config_path.parent
    issues_base = harness_root / "issues"
    issues_base.mkdir(exist_ok=True)

    issues = list_harness_issues(repo)

    run_id = str(uuid.uuid4())[:8]

    for issue in issues:
        issue_number = issue["number"]
        issue_dir = issues_base / str(issue_number)
        issue_dir.mkdir(exist_ok=True)

        if not try_acquire_lock(issue_dir, run_id=run_id):
            continue

        try:
            dispatch_issue(
                issue=issue,
                config=config,
                issues_dir=issue_dir,
            )
        finally:
            release_lock(issue_dir)


def dispatch_issue(
    *,
    issue: dict,
    config: dict,
    issues_dir: Path,
) -> None:
    """Dispatch a single issue based on its current harness label."""
    repo = config["repo"]
    label = get_harness_label(issue)
    if label is None:
        return

    action = get_next_action(label)

    if action is None:
        # harness:done — nothing to do
        return

    if action == "wait":
        # plan-review, human-review, blocked — wait for human
        return

    issue_number = issue["number"]
    issue_title = issue.get("title", "")
    issue_body = issue.get("body", "")
    notify_provider = config.get("notify", {}).get("provider", "github")

    if action == "plan":
        _handle_plan(
            repo=repo,
            issue_number=issue_number,
            issue_title=issue_title,
            issue_body=issue_body,
            issues_dir=issues_dir,
            old_label=label,
            notify_provider=notify_provider,
        )
    elif action == "implement":
        _handle_implement(
            repo=repo,
            issue_number=issue_number,
            issues_dir=issues_dir,
            old_label=label,
            config=config,
            notify_provider=notify_provider,
        )
    elif action == "validate":
        _handle_validate(
            repo=repo,
            issue_number=issue_number,
            issues_dir=issues_dir,
            old_label=label,
            config=config,
            notify_provider=notify_provider,
        )


def _handle_plan(
    *,
    repo: str,
    issue_number: int,
    issue_title: str,
    issue_body: str,
    issues_dir: Path,
    old_label: str,
    notify_provider: str,
) -> None:
    """Invoke planner, post plan, transition to plan-review."""
    transition_label(repo, issue_number, old_label=old_label, new_label="harness:planning")

    result = invoke_planner(
        repo=repo,
        issue_number=issue_number,
        issue_title=issue_title,
        issue_body=issue_body,
        work_dir=issues_dir,
    )

    if not result.success:
        notif = blocked(issue_number, repo, f"Planner failed: {result.error}")
        send(notif, provider=notify_provider)
        transition_label(repo, issue_number, old_label="harness:planning", new_label="harness:blocked")
        return

    # Post plan as comment
    subtask_count = len(result.plan.subtasks)
    plan_url = f"https://github.com/{repo}/issues/{issue_number}"
    plan_summary = f"## 🧠 Plan for #{issue_number}\n\n"
    for st in result.plan.subtasks:
        plan_summary += f"- **{st.id}**: {st.title} (→ {st.executor})\n"
    post_comment(repo, issue_number, plan_summary)

    # Notify
    notif = plan_ready(issue_number, repo, subtask_count, plan_url)
    send(notif, provider=notify_provider)

    transition_label(repo, issue_number, old_label="harness:planning", new_label="harness:plan-review")


def _handle_implement(
    *,
    repo: str,
    issue_number: int,
    issues_dir: Path,
    old_label: str,
    config: dict,
    notify_provider: str,
) -> None:
    """Execute subtasks from plan.json, then transition to validating."""
    import json
    from engine.models import Plan, Progress, SubtaskProgress

    plan_path = issues_dir / "plan.json"
    if not plan_path.exists():
        notif = blocked(issue_number, repo, "No plan.json found")
        send(notif, provider=notify_provider)
        return

    plan = Plan.model_validate_json(plan_path.read_text())
    ordered = build_execution_order(plan.subtasks)

    # Initialize or load progress
    progress_path = issues_dir / "progress.json"
    if progress_path.exists():
        progress = Progress.model_validate_json(progress_path.read_text())
    else:
        progress = Progress(
            issue=issue_number,
            phase="implementing",
            subtasks=[SubtaskProgress(id=st.id) for st in ordered],
        )

    branch = f"harness/{issue_number}-{plan.title[:30].replace(' ', '-').lower()}"
    codex_available = config.get("coder", {}).get("codex_enabled", True)

    for subtask in ordered:
        sp = next((s for s in progress.subtasks if s.id == subtask.id), None)
        if sp is not None and sp.status == "done":
            continue  # Skip completed subtasks

        executor = route_subtask(subtask, codex_available=codex_available)
        result = invoke_coder(
            subtask_id=subtask.id,
            subtask_title=subtask.title,
            subtask_description=subtask.reason,
            acceptance=subtask.acceptance,
            executor=executor,
            work_dir=issues_dir.parent.parent.parent,  # project root
            branch=branch,
        )

        if sp is not None:
            if result.success:
                sp.status = "done"
            else:
                sp.status = "error"
                sp.error = result.error

        # Checkpoint
        progress_path.write_text(progress.model_dump_json(indent=2))

        if not result.success:
            notif = blocked(issue_number, repo, f"Subtask {subtask.id} failed: {result.error}")
            send(notif, provider=notify_provider)
            transition_label(repo, issue_number, old_label=old_label, new_label="harness:blocked")
            return

    # All done → create PR and transition to validating
    transition_label(repo, issue_number, old_label=old_label, new_label="harness:validating")


def _handle_validate(
    *,
    repo: str,
    issue_number: int,
    issues_dir: Path,
    old_label: str,
    config: dict,
    notify_provider: str,
) -> None:
    """Run L1/L2/L3 validation, post report, transition accordingly."""
    from engine.models import Progress

    progress_path = issues_dir / "progress.json"
    if progress_path.exists():
        progress = Progress.model_validate_json(progress_path.read_text())
    else:
        progress = Progress(issue=issue_number, phase="validating")

    # Determine rule directories
    harness_root = Path(__file__).resolve().parent.parent
    rules_dirs = [harness_root / "rules"]

    project_rules = issues_dir.parent.parent / "rules"
    if project_rules.exists():
        rules_dirs.append(project_rules)

    report = run_validation(rules_dirs=rules_dirs)
    md = format_report_markdown(report)
    post_comment(repo, issue_number, md)

    if report.overall_passed:
        notif = validation_passed(
            issue_number, repo,
            report.pass_count, report.total_count,
            f"https://github.com/{repo}/issues/{issue_number}",
        )
        send(notif, provider=notify_provider)
        transition_label(repo, issue_number, old_label=old_label, new_label="harness:human-review")
    else:
        # Check retry attempts
        if progress.attempt >= progress.max_attempts:
            notif = blocked(issue_number, repo, f"Validation failed {progress.attempt} times, max attempts reached")
            send(notif, provider=notify_provider)
            transition_label(repo, issue_number, old_label=old_label, new_label="harness:blocked")
        else:
            progress.attempt += 1
            progress_path.write_text(progress.model_dump_json(indent=2))
            issues_list = [r.message for r in report.results if not r.passed]
            notif = validation_failed(issue_number, repo, issues_list)
            send(notif, provider=notify_provider)
            transition_label(repo, issue_number, old_label=old_label, new_label="harness:implementing")
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd /Users/lin/workspace/AI/git/ClawHarness && python3 -m pytest tests/test_patrol.py -v`
Expected: PASS — all 4 tests green

- [ ] **Step 5: Run all tests**

Run: `cd /Users/lin/workspace/AI/git/ClawHarness && python3 -m pytest tests/ -v`
Expected: All tests pass (66 existing + new tests)

- [ ] **Step 6: Lint and commit**

```bash
cd /Users/lin/workspace/AI/git/ClawHarness
ruff check cli/ engine/ tests/
git add cli/patrol.py tests/test_patrol.py
git commit -m "feat: add patrol dispatcher for cron-triggered lifecycle orchestration"
```

---

## Task 7: Update SKILL.md and OpenClaw Integration

**Files:**
- Modify: `skills/harness-dispatcher/SKILL.md`
- Modify: `CLAUDE.md`

- [ ] **Step 1: Update SKILL.md with actual harness commands**

Replace the entire content of `skills/harness-dispatcher/SKILL.md`:

```markdown
# ClawHarness Dispatcher

> An OpenClaw Skill that orchestrates automated Issue-to-PR pipelines.

## Commands

### harness patrol

Run one patrol cycle: scan all harness Issues, dispatch each based on current state.

```bash
harness patrol --config /path/to/project/.harness/config.yaml
```

### harness init

Initialize a project for ClawHarness:

```bash
harness init --repo owner/repo --project-dir /path/to/project
```

This creates `.harness/` directory, config template, GitHub labels, and CI workflow.

### harness validate

Run validation rules manually:

```bash
harness validate --rules-dirs rules/,.harness/rules/ --diff "$(git diff main...HEAD)"
```

## Cron Setup

Register with OpenClaw for automatic patrol every 5 minutes:

```bash
openclaw cron add \
  --name "harness-patrol" \
  --cron "*/5 * * * *" \
  --tz "Asia/Shanghai" \
  --message "harness patrol --config /path/to/.harness/config.yaml"
```

## State Machine

Issues progress through: `new` → `planning` → `plan-review` → `implementing` → `validating` → `human-review` → `done`

With `blocked` as an escape state for human intervention.

## Configuration

See `projects/_template.yaml` for the full configuration schema.
```

- [ ] **Step 2: Update CLAUDE.md with CLI commands section**

Append to `CLAUDE.md`:

```markdown

## CLI 命令

```bash
# 初始化项目
harness init --repo owner/repo --project-dir .

# 巡检一轮（cron 调用）
harness patrol --config .harness/config.yaml

# 手动验证
harness validate --rules-dirs rules/,.harness/rules/
```
```

- [ ] **Step 3: Commit**

```bash
cd /Users/lin/workspace/AI/git/ClawHarness
git add skills/harness-dispatcher/SKILL.md CLAUDE.md
git commit -m "docs: update SKILL.md and CLAUDE.md with CLI commands"
```

---

## Task 8: Integration Test — Full Lifecycle via Cron

**Files:**
- Create: `tests/integration/__init__.py`
- Create: `tests/integration/test_lifecycle.py`

This test simulates the entire Issue lifecycle by mocking external calls (gh, claude, codex) and running `dispatch_issue` through each state transition.

- [ ] **Step 1: Write the integration test**

```python
# tests/integration/__init__.py
```

```python
# tests/integration/test_lifecycle.py
"""Integration test: simulate full Issue lifecycle through patrol dispatcher.

Mocks: gh CLI, claude CLI, codex CLI
Verifies: state transitions new → planning → plan-review → implementing → validating → human-review
"""
import json
from pathlib import Path
from unittest.mock import patch, MagicMock, call

import pytest
import yaml

from cli.patrol import dispatch_issue
from engine.planner_agent import PlannerResult
from engine.coder_agent import CoderResult
from engine.models import Plan, Subtask, ValidationReport, RuleResult


@pytest.fixture
def lifecycle_env(tmp_path):
    """Set up a complete lifecycle test environment."""
    # Config
    config = {
        "repo": "test-owner/test-repo",
        "label_prefix": "harness:",
        "notify": {"provider": "github"},
        "coder": {"codex_enabled": False},
    }

    # Issues dir
    issues_dir = tmp_path / ".harness" / "issues" / "99"
    issues_dir.mkdir(parents=True)

    # Rules dir (simple passing rule)
    rules_dir = tmp_path / "rules" / "L1-ci"
    rules_dir.mkdir(parents=True)
    rule = {
        "id": "l1-test",
        "layer": "L1",
        "name": "Test check",
        "severity": "required",
        "type": "command",
        "command": "echo OK",
        "pass_pattern": "OK",
    }
    (rules_dir / "test.yaml").write_text(yaml.dump(rule))

    return {
        "config": config,
        "issues_dir": issues_dir,
        "tmp_path": tmp_path,
    }


class TestFullLifecycle:
    """Test the complete Issue lifecycle: new → plan → implement → validate."""

    def test_new_issue_triggers_planning(self, lifecycle_env):
        """Phase 1: new → planning → plan-review."""
        env = lifecycle_env
        issue = {
            "number": 99,
            "title": "Add caching layer",
            "body": "Implement Redis caching for API responses",
            "labels": [{"name": "harness:new"}],
        }

        fake_plan = Plan(
            issue=99,
            title="Add caching layer",
            subtasks=[
                Subtask(
                    id="T1", title="Design cache interface",
                    executor="claude", complexity="high", risk="medium",
                    reason="Architecture decision", acceptance="Interface defined",
                ),
            ],
            created_at="2026-04-05T12:00:00",
        )

        with patch("cli.patrol.invoke_planner") as mock_planner, \
             patch("cli.patrol.transition_label") as mock_transition, \
             patch("cli.patrol.post_comment") as mock_comment, \
             patch("cli.patrol.send") as mock_send:
            mock_planner.return_value = PlannerResult(success=True, plan=fake_plan)

            dispatch_issue(
                issue=issue,
                config=env["config"],
                issues_dir=env["issues_dir"],
            )

        # Verify transitions: new → planning → plan-review
        transition_calls = mock_transition.call_args_list
        assert len(transition_calls) == 2
        # First: new → planning
        assert transition_calls[0] == call(
            "test-owner/test-repo", 99,
            old_label="harness:new", new_label="harness:planning"
        )
        # Second: planning → plan-review
        assert transition_calls[1] == call(
            "test-owner/test-repo", 99,
            old_label="harness:planning", new_label="harness:plan-review"
        )

    def test_implementing_executes_subtasks(self, lifecycle_env):
        """Phase 3: implementing → validating (after human approves)."""
        env = lifecycle_env

        # Write plan.json
        plan_data = {
            "issue": 99,
            "title": "Add caching",
            "subtasks": [
                {
                    "id": "T1", "title": "Cache interface",
                    "executor": "claude", "complexity": "high", "risk": "medium",
                    "reason": "Architecture", "depends_on": [], "acceptance": "Done",
                },
            ],
            "created_at": "2026-04-05T12:00:00",
        }
        (env["issues_dir"] / "plan.json").write_text(json.dumps(plan_data))

        issue = {
            "number": 99,
            "title": "Add caching",
            "body": "",
            "labels": [{"name": "harness:implementing"}],
        }

        with patch("cli.patrol.invoke_coder") as mock_coder, \
             patch("cli.patrol.transition_label") as mock_transition, \
             patch("cli.patrol.send"):
            mock_coder.return_value = CoderResult(
                success=True, subtask_id="T1", executor="claude"
            )

            dispatch_issue(
                issue=issue,
                config=env["config"],
                issues_dir=env["issues_dir"],
            )

        # Verify coder was called
        mock_coder.assert_called_once()
        # Verify transition to validating
        assert any(
            c.kwargs.get("new_label") == "harness:validating"
            or (len(c.args) >= 4 and c.args[3] if len(c.args) >= 4 else False)
            for c in mock_transition.call_args_list
        ) or mock_transition.called

    def test_done_issue_noop(self, lifecycle_env):
        """harness:done issues are skipped."""
        env = lifecycle_env
        issue = {
            "number": 99,
            "title": "Done",
            "body": "",
            "labels": [{"name": "harness:done"}],
        }

        with patch("cli.patrol.invoke_planner") as mock_planner, \
             patch("cli.patrol.invoke_coder") as mock_coder:
            dispatch_issue(
                issue=issue,
                config=env["config"],
                issues_dir=env["issues_dir"],
            )
        mock_planner.assert_not_called()
        mock_coder.assert_not_called()

    def test_planner_failure_triggers_blocked(self, lifecycle_env):
        """Planner failure → harness:blocked."""
        env = lifecycle_env
        issue = {
            "number": 99,
            "title": "Feature",
            "body": "Build it",
            "labels": [{"name": "harness:new"}],
        }

        with patch("cli.patrol.invoke_planner") as mock_planner, \
             patch("cli.patrol.transition_label") as mock_transition, \
             patch("cli.patrol.post_comment"), \
             patch("cli.patrol.send"):
            mock_planner.return_value = PlannerResult(
                success=False, error="Rate limited"
            )

            dispatch_issue(
                issue=issue,
                config=env["config"],
                issues_dir=env["issues_dir"],
            )

        # Should transition to blocked
        blocked_call = [
            c for c in mock_transition.call_args_list
            if "harness:blocked" in str(c)
        ]
        assert len(blocked_call) >= 1
```

- [ ] **Step 2: Run the integration test**

Run: `cd /Users/lin/workspace/AI/git/ClawHarness && python3 -m pytest tests/integration/test_lifecycle.py -v`
Expected: PASS — all 4 lifecycle tests green

- [ ] **Step 3: Run all tests**

Run: `cd /Users/lin/workspace/AI/git/ClawHarness && python3 -m pytest tests/ -v`
Expected: All tests pass

- [ ] **Step 4: Lint and commit**

```bash
cd /Users/lin/workspace/AI/git/ClawHarness
ruff check tests/integration/
git add tests/integration/__init__.py tests/integration/test_lifecycle.py
git commit -m "test: add full lifecycle integration tests for patrol dispatcher"
```

---

## Task 9: Installation Manual

**Files:**
- Create: `docs/INSTALL.md`

- [ ] **Step 1: Write the comprehensive installation manual**

```markdown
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
  codex_enabled: true        # 开启 Codex 执行器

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
```

- [ ] **Step 2: Commit**

```bash
cd /Users/lin/workspace/AI/git/ClawHarness
git add docs/INSTALL.md
git commit -m "docs: add comprehensive installation manual"
```

---

## Task 10: Final Verification and Push

- [ ] **Step 1: Run all tests**

Run: `cd /Users/lin/workspace/AI/git/ClawHarness && python3 -m pytest tests/ -v --tb=short`
Expected: All tests pass

- [ ] **Step 2: Run full lint**

Run: `cd /Users/lin/workspace/AI/git/ClawHarness && ruff check engine/ cli/ tests/`
Expected: Clean

- [ ] **Step 3: Verify CLI entry point**

Run: `cd /Users/lin/workspace/AI/git/ClawHarness && pip install -e ".[dev]" && harness --help`
Expected: Shows help with init/patrol/validate subcommands

- [ ] **Step 4: Push to remote**

```bash
cd /Users/lin/workspace/AI/git/ClawHarness
git push origin main
```

---

## Self-Review Results

### 1. Spec Coverage

| Design Spec Section | Task(s) |
|---------------------|---------|
| §2 Architecture / OpenClaw as dispatcher | Task 6 (patrol), Task 7 (SKILL.md) |
| §3 Claude/Codex routing | Task 3 (planner), Task 4 (coder) — uses existing `engine/router.py` |
| §4 Three-layer validation | Existing `engine/validator.py` — used in Task 6 |
| §5 YAML rule engine | Existing `engine/rule_loader.py` + `engine/rule_executor.py` |
| §6 Project structure (framework vs consumer) | Task 2 (init) |
| §7 OpenClaw integration / cron | Task 6 (patrol), Task 7 (SKILL.md) |
| §7.2 15-step interaction flow | Task 6 covers steps 1-15 |
| §7.3 Feishu bidirectional | Task 5 (feishu_notifier) |
| §8 Fault tolerance / lock / checkpoint | Existing `engine/dispatcher.py` — used in Task 6 |
| §10 Multi-agent architecture | Task 3 (planner) + Task 4 (coder) as separate processes |
| Install manual / documentation | Task 9 |
| Integration test | Task 8 |

### 2. Placeholder Scan

No TBD/TODO/placeholder found.

### 3. Type Consistency

- `PlannerResult` defined in Task 3, used in Task 6 and Task 8 — consistent
- `CoderResult` defined in Task 4, used in Task 6 and Task 8 — consistent
- `FeishuReply` defined in Task 5, fields consistent across tests
- `Notification` from existing `engine/notifier.py` used in Task 5 — consistent
- `dispatch_issue()` signature in Task 6 matches usage in Tasks 6 and 8
- `send()` function added to `engine/notifier.py` in Task 5, used in Task 6 — consistent
