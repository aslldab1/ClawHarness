"""Claude/Codex task routing and dependency ordering."""
from __future__ import annotations

from engine.models import Subtask


def route_subtask(subtask: Subtask, *, codex_available: bool = True) -> str:
    if subtask.executor == "codex" and not codex_available:
        return "claude"
    return subtask.executor


def build_execution_order(subtasks: list[Subtask]) -> list[Subtask]:
    by_id = {st.id: st for st in subtasks}
    visited: set[str] = set()
    in_stack: set[str] = set()
    result: list[Subtask] = []

    def visit(task_id: str) -> None:
        if task_id in in_stack:
            raise ValueError(f"Circular dependency detected involving {task_id}")
        if task_id in visited:
            return
        in_stack.add(task_id)
        task = by_id[task_id]
        for dep_id in task.depends_on:
            if dep_id in by_id:
                visit(dep_id)
        in_stack.discard(task_id)
        visited.add(task_id)
        result.append(task)

    for st in subtasks:
        visit(st.id)
    return result
