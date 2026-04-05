"""Tests for engine.planner_agent module."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

from engine.planner_agent import PlannerResult, invoke_planner

VALID_PLAN_JSON = json.dumps(
    {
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
)


class TestInvokePlanner:
    @patch("engine.planner_agent._run_claude_code")
    def test_returns_planner_result_on_success(self, mock_run: object, tmp_path: Path) -> None:
        mock_run.return_value = (0, VALID_PLAN_JSON)  # type: ignore[attr-defined]

        result = invoke_planner(
            repo="owner/repo",
            issue_number=42,
            issue_title="Test feature",
            issue_body="Implement X",
            work_dir=tmp_path,
        )

        assert isinstance(result, PlannerResult)
        assert result.success is True
        assert result.plan is not None
        assert result.plan.issue == 42
        assert result.plan.title == "Test feature"
        assert len(result.plan.subtasks) == 1
        assert result.plan.subtasks[0].id == "T1"

    @patch("engine.planner_agent._run_claude_code")
    def test_returns_failure_on_nonzero_exit(self, mock_run: object, tmp_path: Path) -> None:
        mock_run.return_value = (1, "Error")  # type: ignore[attr-defined]

        result = invoke_planner(
            repo="owner/repo",
            issue_number=42,
            issue_title="Test feature",
            issue_body="Implement X",
            work_dir=tmp_path,
        )

        assert result.success is False
        assert "exited with code 1" in result.error

    @patch("engine.planner_agent._run_claude_code")
    def test_returns_failure_on_invalid_json(self, mock_run: object, tmp_path: Path) -> None:
        mock_run.return_value = (0, "not json at all")  # type: ignore[attr-defined]

        result = invoke_planner(
            repo="owner/repo",
            issue_number=42,
            issue_title="Test feature",
            issue_body="Implement X",
            work_dir=tmp_path,
        )

        assert result.success is False
        assert "Failed to parse JSON" in result.error

    @patch("engine.planner_agent._run_claude_code")
    def test_writes_plan_json_to_work_dir(self, mock_run: object, tmp_path: Path) -> None:
        mock_run.return_value = (0, VALID_PLAN_JSON)  # type: ignore[attr-defined]

        invoke_planner(
            repo="owner/repo",
            issue_number=42,
            issue_title="Test feature",
            issue_body="Implement X",
            work_dir=tmp_path,
        )

        plan_file = tmp_path / "plan.json"
        assert plan_file.exists()

        data = json.loads(plan_file.read_text())
        assert data["issue"] == 42
        assert data["title"] == "Test feature"
        assert len(data["subtasks"]) == 1
