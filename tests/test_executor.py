"""Tests for engine.executor module."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest

from engine.executor import run_subtask, update_heartbeat
from engine.models import Progress, SubtaskProgress


@pytest.fixture()
def progress_file(tmp_path: Path) -> Path:
    """Write a progress.json with two pending subtasks."""
    progress = Progress(
        issue=95,
        phase="implementing",
        locked_by="run-1",
        subtasks=[
            SubtaskProgress(id="T1", status="pending"),
            SubtaskProgress(id="T2", status="pending"),
        ],
    )
    path = tmp_path / "progress.json"
    path.write_text(progress.model_dump_json(indent=2))
    return path


class TestRunSubtask:
    def test_successful_command_marks_done(self, progress_file: Path) -> None:
        result = run_subtask(
            progress_file=progress_file, subtask_id="T1", command="echo hello"
        )
        assert result is True

        progress = Progress.model_validate_json(progress_file.read_text())
        t1 = next(st for st in progress.subtasks if st.id == "T1")
        assert t1.status == "done"
        assert t1.started_at is not None
        assert t1.completed_at is not None

    def test_failed_command_marks_error(self, progress_file: Path) -> None:
        result = run_subtask(
            progress_file=progress_file, subtask_id="T1", command="exit 1"
        )
        assert result is False

        progress = Progress.model_validate_json(progress_file.read_text())
        t1 = next(st for st in progress.subtasks if st.id == "T1")
        assert t1.status == "error"
        assert t1.error is not None
        assert "Exit code 1" in t1.error


class TestUpdateHeartbeat:
    def test_updates_heartbeat_timestamp(self, progress_file: Path) -> None:
        before = datetime.now()
        update_heartbeat(progress_file)

        progress = Progress.model_validate_json(progress_file.read_text())
        assert progress.heartbeat is not None
        assert progress.heartbeat >= before
