"""Tests for engine.router — routing and dependency ordering."""
from __future__ import annotations

import pytest

from engine.models import Subtask
from engine.router import build_execution_order, route_subtask


def _make_subtask(
    id: str = "T1",
    executor: str = "claude",
    complexity: str = "medium",
    risk: str = "medium",
    depends_on: list[str] | None = None,
) -> Subtask:
    return Subtask(
        id=id,
        title=f"Task {id}",
        executor=executor,
        complexity=complexity,
        risk=risk,
        reason="test reason",
        depends_on=depends_on or [],
        acceptance="done",
    )


class TestRouteSubtask:
    def test_claude_for_high_risk(self) -> None:
        st = _make_subtask(executor="claude", risk="high")
        assert route_subtask(st) == "claude"

    def test_codex_for_low_risk(self) -> None:
        st = _make_subtask(executor="codex", risk="low")
        assert route_subtask(st) == "codex"

    def test_respects_explicit_executor(self) -> None:
        st = _make_subtask(executor="claude")
        assert route_subtask(st) == "claude"
        st2 = _make_subtask(executor="codex")
        assert route_subtask(st2) == "codex"

    def test_fallback_codex_to_claude(self) -> None:
        st = _make_subtask(executor="codex")
        assert route_subtask(st, codex_available=False) == "claude"


class TestBuildExecutionOrder:
    def test_respects_dependencies(self) -> None:
        t1 = _make_subtask(id="T1", depends_on=[])
        t2 = _make_subtask(id="T2", depends_on=["T1"])
        t3 = _make_subtask(id="T3", depends_on=["T1"])
        # Pass in reverse order to prove dependencies are respected
        order = build_execution_order([t3, t2, t1])
        ids = [t.id for t in order]
        assert ids.index("T1") < ids.index("T2")
        assert ids.index("T1") < ids.index("T3")

    def test_independent_tasks_maintain_order(self) -> None:
        t1 = _make_subtask(id="T1")
        t2 = _make_subtask(id="T2")
        t3 = _make_subtask(id="T3")
        order = build_execution_order([t1, t2, t3])
        assert [t.id for t in order] == ["T1", "T2", "T3"]

    def test_circular_dependency_raises(self) -> None:
        t1 = _make_subtask(id="T1", depends_on=["T2"])
        t2 = _make_subtask(id="T2", depends_on=["T1"])
        with pytest.raises(ValueError, match="Circular dependency"):
            build_execution_order([t1, t2])
