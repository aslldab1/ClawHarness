"""Tests for engine.rule_loader."""
import pytest
import yaml

from engine.rule_loader import load_rules, load_rules_from_dirs


class TestLoadRules:
    def test_loads_all_enabled_rules(self, tmp_rules_dir):
        rules = load_rules(tmp_rules_dir)
        ids = {r.id for r in rules}
        assert "l1-lint" in ids
        assert "l1-coverage" in ids
        assert "l3-security" in ids
        assert "l3-disabled" not in ids

    def test_rules_sorted_by_layer(self, tmp_rules_dir):
        rules = load_rules(tmp_rules_dir)
        layers = [r.layer for r in rules]
        l1_indices = [i for i, layer in enumerate(layers) if layer == "L1"]
        l3_indices = [i for i, layer in enumerate(layers) if layer == "L3"]
        assert all(i < j for i in l1_indices for j in l3_indices)

    def test_skips_non_yaml_files(self, tmp_rules_dir):
        (tmp_rules_dir / "L1-ci" / "readme.txt").write_text("just a readme")
        rules = load_rules(tmp_rules_dir)
        assert len(rules) == 3

    def test_skips_underscore_files(self, tmp_rules_dir):
        schema = {
            "id": "schema-rule", "layer": "L1", "name": "Schema",
            "type": "command", "command": "echo ok",
        }
        (tmp_rules_dir / "L1-ci" / "_schema.yaml").write_text(yaml.dump(schema))
        rules = load_rules(tmp_rules_dir)
        ids = {r.id for r in rules}
        assert "schema-rule" not in ids

    def test_invalid_yaml_raises(self, tmp_rules_with_invalid):
        with pytest.raises(ValueError, match="Failed to load rule"):
            load_rules(tmp_rules_with_invalid)

    def test_empty_dir_returns_empty(self, tmp_path):
        empty = tmp_path / "empty"
        empty.mkdir()
        assert load_rules(empty) == []

    def test_nonexistent_dir_returns_empty(self, tmp_path):
        assert load_rules(tmp_path / "nonexistent") == []


class TestLoadRulesFromDirs:
    def test_merges_project_rules(self, tmp_rules_with_project):
        framework_dir = tmp_rules_with_project
        project_dir = framework_dir / "project"
        rules = load_rules_from_dirs([framework_dir, project_dir])
        ids = {r.id for r in rules}
        assert "proj-custom" in ids

    def test_merges_framework_and_project(self, tmp_rules_with_project):
        framework_dir = tmp_rules_with_project
        project_dir = framework_dir / "project"
        rules = load_rules_from_dirs([framework_dir, project_dir])
        ids = {r.id for r in rules}
        assert "l1-lint" in ids
        assert "l1-coverage" in ids
        assert "l3-security" in ids
        assert "proj-custom" in ids

    def test_project_rule_overrides_framework(self, tmp_rules_dir):
        # Create a project dir with a rule that has the same ID as a framework rule
        project_dir = tmp_rules_dir / "project-override"
        project_dir.mkdir()
        override_rule = {
            "id": "l1-lint",
            "layer": "L1",
            "name": "Custom Lint Override",
            "severity": "recommended",
            "type": "command",
            "command": "echo CUSTOM_LINT",
            "pass_pattern": "CUSTOM_LINT",
            "fail_message": "Custom lint failed",
        }
        (project_dir / "lint-override.yaml").write_text(yaml.dump(override_rule))
        rules = load_rules_from_dirs([tmp_rules_dir, project_dir])
        lint_rules = [r for r in rules if r.id == "l1-lint"]
        assert len(lint_rules) == 1
        assert lint_rules[0].name == "Custom Lint Override"
