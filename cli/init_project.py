from __future__ import annotations

import shutil
from pathlib import Path

import yaml

from cli.github_client import create_labels


def init_project(
    *,
    project_dir: Path,
    repo: str,
    harness_dir: Path | None = None,
) -> None:
    """Initialise a project directory for use with ClawHarness.

    1. Create ``.harness/`` with ``rules/`` and ``issues/`` subdirs.
    2. Generate ``config.yaml`` from the built-in template (skip if exists).
    3. Copy ``harness-ci.yml`` workflow into ``.github/workflows/``.
    4. Append ``.harness/issues/`` to ``.gitignore``.
    5. Create harness labels on the remote repository.
    """
    if harness_dir is None:
        harness_dir = Path(__file__).resolve().parent.parent

    # 1. Create .harness directory structure
    harness_path = project_dir / ".harness"
    (harness_path / "rules").mkdir(parents=True, exist_ok=True)
    (harness_path / "issues").mkdir(parents=True, exist_ok=True)

    # 2. Generate config.yaml from template (skip if exists)
    config_path = harness_path / "config.yaml"
    if not config_path.exists():
        template_path = harness_dir / "skills" / "harness-dispatcher" / "projects" / "_template.yaml"
        with open(template_path) as f:
            config_data = yaml.safe_load(f)
        config_data["repo"] = repo
        with open(config_path, "w") as f:
            yaml.dump(config_data, f, default_flow_style=False, sort_keys=False)

    # 3. Copy harness-ci.yml workflow
    workflows_dir = project_dir / ".github" / "workflows"
    workflows_dir.mkdir(parents=True, exist_ok=True)
    ci_src = harness_dir / ".github" / "workflows" / "harness-ci.yml"
    ci_dst = workflows_dir / "harness-ci.yml"
    shutil.copy2(ci_src, ci_dst)

    # 4. Add .harness/issues/ to .gitignore
    gitignore_path = project_dir / ".gitignore"
    gitignore_entry = ".harness/issues/"
    if gitignore_path.exists():
        existing = gitignore_path.read_text()
        if gitignore_entry not in existing:
            with open(gitignore_path, "a") as f:
                if existing and not existing.endswith("\n"):
                    f.write("\n")
                f.write(gitignore_entry + "\n")
    else:
        gitignore_path.write_text(gitignore_entry + "\n")

    # 5. Create labels on the remote repository
    create_labels(repo)
