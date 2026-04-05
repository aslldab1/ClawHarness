"""Load and validate YAML rule files from directories."""
from __future__ import annotations

from pathlib import Path

import yaml

from engine.models import RuleDefinition

LAYER_ORDER = {"L1": 0, "L2": 1, "L3": 2}


def load_rules(rules_dir: Path | str) -> list[RuleDefinition]:
    rules_dir = Path(rules_dir)
    if not rules_dir.exists():
        return []
    rules: list[RuleDefinition] = []
    for yaml_path in sorted(rules_dir.rglob("*.yaml")):
        if yaml_path.name.startswith("_"):
            continue
        try:
            raw = yaml.safe_load(yaml_path.read_text())
        except yaml.YAMLError as e:
            raise ValueError(f"Failed to load rule {yaml_path}: {e}") from e
        if not isinstance(raw, dict) or "id" not in raw:
            raise ValueError(f"Failed to load rule {yaml_path}: missing 'id' field")
        try:
            rule = RuleDefinition(**raw)
        except Exception as e:
            raise ValueError(f"Failed to load rule {yaml_path}: {e}") from e
        if rule.enabled:
            rules.append(rule)
    rules.sort(key=lambda r: LAYER_ORDER.get(r.layer, 99))
    return rules


def load_rules_from_dirs(dirs: list[Path | str]) -> list[RuleDefinition]:
    rules_by_id: dict[str, RuleDefinition] = {}
    for d in dirs:
        for rule in load_rules(d):
            rules_by_id[rule.id] = rule
    result = list(rules_by_id.values())
    result.sort(key=lambda r: LAYER_ORDER.get(r.layer, 99))
    return result
