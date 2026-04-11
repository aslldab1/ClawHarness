"""Tests for engine.state_engine."""
import pytest
from pathlib import Path
from engine.state_engine import (
    load_rules, match, _evaluate_condition, Condition,
    StateRule, Transition, Action, MatchResult,
)


class TestEvaluateCondition:
    def test_eq_match(self):
        c = Condition(field="meta.evaluator_result", op="==", value="pass")
        ctx = {"meta": {"evaluator_result": "pass"}}
        assert _evaluate_condition(c, ctx) is True

    def test_eq_no_match(self):
        c = Condition(field="meta.evaluator_result", op="==", value="pass")
        ctx = {"meta": {"evaluator_result": "fail"}}
        assert _evaluate_condition(c, ctx) is False

    def test_lt(self):
        c = Condition(field="meta.generator_attempts", op="<", value=3)
        assert _evaluate_condition(c, {"meta": {"generator_attempts": 2}}) is True
        assert _evaluate_condition(c, {"meta": {"generator_attempts": 3}}) is False

    def test_gte(self):
        c = Condition(field="meta.generator_attempts", op=">=", value=3)
        assert _evaluate_condition(c, {"meta": {"generator_attempts": 3}}) is True
        assert _evaluate_condition(c, {"meta": {"generator_attempts": 2}}) is False

    def test_in_list(self):
        c = Condition(field="meta.evaluator_result", op="in", value=["pending", None])
        assert _evaluate_condition(c, {"meta": {"evaluator_result": "pending"}}) is True
        assert _evaluate_condition(c, {"meta": {"evaluator_result": None}}) is True
        assert _evaluate_condition(c, {"meta": {"evaluator_result": "pass"}}) is False

    def test_none_value_comparisons(self):
        c = Condition(field="meta.missing", op="<", value=3)
        assert _evaluate_condition(c, {"meta": {}}) is False

    def test_nested_field(self):
        c = Condition(field="children.all_closed", op="==", value=True)
        ctx = {"children": {"all_closed": True}}
        assert _evaluate_condition(c, ctx) is True

    def test_eq_bool(self):
        c = Condition(field="issue.has_parent", op="==", value=False)
        assert _evaluate_condition(c, {"issue": {"has_parent": False}}) is True
        assert _evaluate_condition(c, {"issue": {"has_parent": True}}) is False


class TestMatch:
    def _make_rules(self):
        return {
            "harness:validating": StateRule(
                state="harness:validating",
                transitions=(
                    Transition(
                        name="evaluator_pass",
                        description="pass",
                        conditions=(Condition("meta.evaluator_result", "==", "pass"),),
                        actions=(Action(type="set_label", value="harness:human-review"),),
                    ),
                    Transition(
                        name="evaluator_fail_retry",
                        description="fail retry",
                        conditions=(
                            Condition("meta.evaluator_result", "==", "fail"),
                            Condition("meta.generator_attempts", "<", 3),
                        ),
                        actions=(
                            Action(type="set_label", value="harness:implementing"),
                            Action(type="reopen_failed_children"),
                        ),
                    ),
                    Transition(
                        name="evaluator_pending",
                        description="pending",
                        conditions=(Condition("meta.evaluator_result", "in", ["pending", None]),),
                        actions=(Action(type="dispatch", skill="evaluator", model="sonnet"),),
                    ),
                ),
            )
        }

    def test_first_match(self):
        rules = self._make_rules()
        ctx = {"meta": {"evaluator_result": "pass", "generator_attempts": 0}}
        result = match(rules, "harness:validating", ctx)
        assert result is not None
        assert result.transition_name == "evaluator_pass"

    def test_second_match(self):
        rules = self._make_rules()
        ctx = {"meta": {"evaluator_result": "fail", "generator_attempts": 1}}
        result = match(rules, "harness:validating", ctx)
        assert result is not None
        assert result.transition_name == "evaluator_fail_retry"

    def test_pending_match(self):
        rules = self._make_rules()
        ctx = {"meta": {"evaluator_result": None}}
        result = match(rules, "harness:validating", ctx)
        assert result is not None
        assert result.transition_name == "evaluator_pending"
        assert result.dispatch_skill == "evaluator"

    def test_no_match_unknown_state(self):
        rules = self._make_rules()
        result = match(rules, "harness:unknown", {"meta": {}})
        assert result is None

    def test_no_match_no_conditions_met(self):
        rules = self._make_rules()
        ctx = {"meta": {"evaluator_result": "fail", "generator_attempts": 5}}
        result = match(rules, "harness:validating", ctx)
        assert result is None

    def test_label_actions(self):
        rules = self._make_rules()
        ctx = {"meta": {"evaluator_result": "pass"}}
        result = match(rules, "harness:validating", ctx)
        assert len(result.label_actions) == 1
        assert result.label_actions[0].value == "harness:human-review"


class TestLoadRules:
    def test_load_from_dir(self, tmp_path):
        yaml_content = """
state: "harness:new"
transitions:
  - name: test_rule
    description: "test"
    conditions:
      - field: "issue.has_parent"
        op: "=="
        value: false
    actions:
      - type: set_label
        value: "harness:planning"
      - type: dispatch
        skill: planner
        model: opus
"""
        (tmp_path / "new.yaml").write_text(yaml_content)
        rules = load_rules(tmp_path)
        assert "harness:new" in rules
        assert len(rules["harness:new"].transitions) == 1
        t = rules["harness:new"].transitions[0]
        assert t.name == "test_rule"
        assert len(t.conditions) == 1
        assert len(t.actions) == 2

    def test_load_empty_dir(self, tmp_path):
        rules = load_rules(tmp_path)
        assert rules == {}

    def test_load_nonexistent_dir(self):
        rules = load_rules("/nonexistent/path")
        assert rules == {}
