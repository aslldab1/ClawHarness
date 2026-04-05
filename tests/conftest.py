"""Shared test fixtures."""
import pytest
import yaml


@pytest.fixture
def tmp_rules_dir(tmp_path):
    l1_dir = tmp_path / "L1-ci"
    l1_dir.mkdir()
    lint_rule = {
        "id": "l1-lint", "layer": "L1", "name": "Lint check",
        "severity": "required", "type": "command",
        "command": "echo LINT_OK", "pass_pattern": "LINT_OK",
        "fail_message": "Lint failed",
    }
    (l1_dir / "lint.yaml").write_text(yaml.dump(lint_rule))
    coverage_rule = {
        "id": "l1-coverage", "layer": "L1", "name": "Coverage check",
        "severity": "required", "type": "command",
        "command": "echo COVERAGE:85.0", "pass_pattern": "COVERAGE:",
        "fail_message": "Coverage below threshold",
    }
    (l1_dir / "coverage.yaml").write_text(yaml.dump(coverage_rule))
    l3_dir = tmp_path / "L3-review"
    l3_dir.mkdir()
    llm_rule = {
        "id": "l3-security", "layer": "L3", "name": "Security scan",
        "severity": "required", "type": "llm",
        "prompt": "Check for security issues in the diff",
        "context": ["diff"],
        "pass_criteria": "No issues found",
        "fail_criteria": "Security vulnerability detected",
    }
    (l3_dir / "security-scan.yaml").write_text(yaml.dump(llm_rule))
    disabled_rule = {
        "id": "l3-disabled", "layer": "L3", "name": "Disabled rule",
        "severity": "info", "type": "command",
        "command": "echo nope", "enabled": False,
    }
    (l3_dir / "disabled.yaml").write_text(yaml.dump(disabled_rule))
    return tmp_path


@pytest.fixture
def tmp_rules_with_invalid(tmp_rules_dir):
    bad_dir = tmp_rules_dir / "L1-ci"
    (bad_dir / "bad.yaml").write_text("not: valid: yaml: [")
    return tmp_rules_dir


@pytest.fixture
def tmp_rules_with_project(tmp_rules_dir):
    project_dir = tmp_rules_dir / "project"
    project_dir.mkdir()
    project_rule = {
        "id": "proj-custom", "layer": "L3", "name": "Project custom rule",
        "severity": "recommended", "type": "grep",
        "pattern": "console\\.log", "target": "diff",
    }
    (project_dir / "custom.yaml").write_text(yaml.dump(project_rule))
    return tmp_rules_dir
