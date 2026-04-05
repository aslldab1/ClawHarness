"""Execute subtasks with heartbeat and checkpoint updates."""
from __future__ import annotations

import subprocess
from datetime import datetime
from pathlib import Path

from engine.models import Progress


def _load_progress(path: Path) -> Progress:
    return Progress.model_validate_json(path.read_text())


def _save_progress(path: Path, progress: Progress) -> None:
    path.write_text(progress.model_dump_json(indent=2))


def update_heartbeat(progress_file: Path) -> None:
    p = _load_progress(progress_file)
    p.heartbeat = datetime.now()
    _save_progress(progress_file, p)


def run_subtask(
    *, progress_file: Path, subtask_id: str, command: str, timeout: int = 600
) -> bool:
    progress = _load_progress(progress_file)
    subtask = next((st for st in progress.subtasks if st.id == subtask_id), None)
    if subtask is None:
        raise ValueError(f"Subtask {subtask_id} not found in progress")

    subtask.status = "running"
    subtask.started_at = datetime.now()
    _save_progress(progress_file, progress)

    try:
        proc = subprocess.run(
            command, shell=True, capture_output=True, text=True, timeout=timeout
        )
        if proc.returncode == 0:
            subtask.status = "done"
            subtask.completed_at = datetime.now()
            _save_progress(progress_file, progress)
            return True
        else:
            subtask.status = "error"
            subtask.error = (
                f"Exit code {proc.returncode}: {(proc.stderr or proc.stdout)[:500]}"
            )
            _save_progress(progress_file, progress)
            return False
    except subprocess.TimeoutExpired:
        subtask.status = "error"
        subtask.error = f"Timeout after {timeout}s"
        _save_progress(progress_file, progress)
        return False
    except Exception as e:
        subtask.status = "error"
        subtask.error = str(e)
        _save_progress(progress_file, progress)
        return False
