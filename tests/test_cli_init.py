from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import yaml

from cli.init_project import init_project

HARNESS_DIR = Path(__file__).resolve().parent.parent


@patch("cli.init_project.create_labels")
def test_creates_harness_directory(mock_labels, tmp_path):
    """Verify .harness/, .harness/rules/, .harness/issues/ are created."""
    init_project(project_dir=tmp_path, repo="owner/repo", harness_dir=HARNESS_DIR)

    assert (tmp_path / ".harness").is_dir()
    assert (tmp_path / ".harness" / "rules").is_dir()
    assert (tmp_path / ".harness" / "issues").is_dir()


@patch("cli.init_project.create_labels")
def test_creates_config_yaml(mock_labels, tmp_path):
    """Verify config.yaml is created with the correct repo field."""
    init_project(project_dir=tmp_path, repo="owner/repo", harness_dir=HARNESS_DIR)

    config_path = tmp_path / ".harness" / "config.yaml"
    assert config_path.exists()

    with open(config_path) as f:
        config = yaml.safe_load(f)
    assert config["repo"] == "owner/repo"


@patch("cli.init_project.create_labels")
def test_does_not_overwrite_existing_config(mock_labels, tmp_path):
    """Pre-create config.yaml and verify it is preserved."""
    harness_path = tmp_path / ".harness"
    harness_path.mkdir(parents=True)
    config_path = harness_path / "config.yaml"
    config_path.write_text("repo: original/repo\ncustom: true\n")

    init_project(project_dir=tmp_path, repo="new/repo", harness_dir=HARNESS_DIR)

    with open(config_path) as f:
        config = yaml.safe_load(f)
    assert config["repo"] == "original/repo"
    assert config["custom"] is True


@patch("cli.init_project.create_labels")
def test_copies_ci_workflow(mock_labels, tmp_path):
    """Verify .github/workflows/harness-ci.yml is copied."""
    init_project(project_dir=tmp_path, repo="owner/repo", harness_dir=HARNESS_DIR)

    ci_path = tmp_path / ".github" / "workflows" / "harness-ci.yml"
    assert ci_path.exists()
    assert ci_path.read_text().strip() != ""


@patch("cli.init_project.create_labels")
def test_adds_gitignore_entry(mock_labels, tmp_path):
    """Pre-create .gitignore and verify .harness/issues/ is appended."""
    gitignore = tmp_path / ".gitignore"
    gitignore.write_text("node_modules/\n")

    init_project(project_dir=tmp_path, repo="owner/repo", harness_dir=HARNESS_DIR)

    content = gitignore.read_text()
    assert ".harness/issues/" in content
    # Original content preserved
    assert "node_modules/" in content


@patch("cli.init_project.create_labels")
def test_calls_create_labels(mock_labels, tmp_path):
    """Verify create_labels is called once with the repo argument."""
    init_project(project_dir=tmp_path, repo="owner/repo", harness_dir=HARNESS_DIR)

    mock_labels.assert_called_once_with("owner/repo")
