"""YAML-driven state transition engine for ClawHarness.

Loads state transition rules from YAML files and matches them against
issue context to produce deterministic dispatch decisions.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


@dataclass(frozen=True)
class Condition:
    """A single condition in a transition rule."""
    field: str
    op: str
    value: Any


@dataclass(frozen=True)
class Action:
    """A single action to execute when a transition matches."""
    type: str
    value: str | None = None
    skill: str | None = None
    model: str | None = None
    target_label: str | None = None


@dataclass(frozen=True)
class Transition:
    """A named transition with conditions and actions."""
    name: str
    description: str
    conditions: tuple[Condition, ...]
    actions: tuple[Action, ...]


@dataclass(frozen=True)
class StateRule:
    """All transitions for a given harness state."""
    state: str
    transitions: tuple[Transition, ...]


@dataclass(frozen=True)
class MatchResult:
    """Result of matching a state rule against issue context."""
    transition_name: str
    actions: tuple[Action, ...]

    @property
    def label_actions(self) -> list[Action]:
        return [a for a in self.actions if a.type == "set_label"]

    @property
    def dispatch_skill(self) -> str | None:
        for a in self.actions:
            if a.type == "dispatch":
                return a.skill
        return None

    @property
    def dispatch_model(self) -> str | None:
        for a in self.actions:
            if a.type == "dispatch":
                return a.model
        return None


def load_rules(rules_dir: str | Path) -> dict[str, StateRule]:
    """Load all YAML state transition rules from a directory.

    Returns a dict keyed by state label (e.g. 'harness:new').
    """
    rules_dir = Path(rules_dir)
    if not rules_dir.exists():
        return {}

    rules: dict[str, StateRule] = {}
    for yaml_path in sorted(rules_dir.glob("*.yaml")):
        raw = yaml.safe_load(yaml_path.read_text())
        if not isinstance(raw, dict) or "state" not in raw:
            continue

        state = raw["state"]
        transitions = []
        for t in raw.get("transitions", []):
            conditions = tuple(
                Condition(field=c["field"], op=c["op"], value=c["value"])
                for c in t.get("conditions", [])
            )
            actions = tuple(
                Action(
                    type=a["type"],
                    value=a.get("value"),
                    skill=a.get("skill"),
                    model=a.get("model"),
                    target_label=a.get("target_label"),
                )
                for a in t.get("actions", [])
            )
            transitions.append(Transition(
                name=t["name"],
                description=t.get("description", ""),
                conditions=conditions,
                actions=actions,
            ))

        rules[state] = StateRule(state=state, transitions=tuple(transitions))

    return rules


def _evaluate_condition(condition: Condition, context: dict[str, Any]) -> bool:
    """Evaluate a single condition against the context dict.

    Context keys use dot notation: 'meta.evaluator_result' looks up
    context['meta']['evaluator_result'].
    """
    # Navigate dot-separated path
    parts = condition.field.split(".")
    value = context
    for part in parts:
        if isinstance(value, dict):
            value = value.get(part)
        else:
            value = None
            break

    op = condition.op
    expected = condition.value

    if op == "==":
        return value == expected
    elif op == "!=":
        return value != expected
    elif op == "<":
        if value is None:
            return False
        return value < expected
    elif op == ">":
        if value is None:
            return False
        return value > expected
    elif op == ">=":
        if value is None:
            return False
        return value >= expected
    elif op == "<=":
        if value is None:
            return False
        return value <= expected
    elif op == "is null":
        return value is None
    elif op == "is not null":
        return value is not None
    elif op == "in":
        return value in (expected if isinstance(expected, list) else [expected])
    else:
        return False


def match(rules: dict[str, StateRule], state: str, context: dict[str, Any]) -> MatchResult | None:
    """Match the first applicable transition for the given state and context.

    Uses first-match semantics: transitions are evaluated in definition order,
    and the first one where ALL conditions are True wins.

    Returns None if no transition matches (caller should use LLM fallback).
    """
    state_rule = rules.get(state)
    if state_rule is None:
        return None

    for transition in state_rule.transitions:
        if all(_evaluate_condition(c, context) for c in transition.conditions):
            return MatchResult(
                transition_name=transition.name,
                actions=transition.actions,
            )

    return None
