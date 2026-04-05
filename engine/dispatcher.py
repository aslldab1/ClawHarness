"""State machine dispatcher with lock mechanism and idempotent dispatch."""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

from engine.models import Progress, SubtaskProgress

ACTION_MAP: dict[str, str | None] = {
    "harness:new": "plan",
    "harness:planning": "plan",
    "harness:plan-review": "wait",
    "harness:implementing": "implement",
    "harness:validating": "validate",
    "harness:human-review": "wait",
    "harness:done": None,
    "harness:blocked": "wait",
}

def get_next_action(label: str) -> str | None:
    return ACTION_MAP.get(label)

def _load_or_create_progress(progress_dir: Path, issue: int = 0) -> Progress:
    path = progress_dir / "progress.json"
    if path.exists():
        return Progress.model_validate_json(path.read_text())
    return Progress(issue=issue, phase="new")

def _save_progress(progress_dir: Path, progress: Progress) -> None:
    path = progress_dir / "progress.json"
    path.write_text(progress.model_dump_json(indent=2))

def try_acquire_lock(progress_dir: Path, *, run_id: str, stale_threshold_min: int = 15) -> bool:
    progress = _load_or_create_progress(progress_dir)
    if progress.locked_by is not None and progress.locked_at is not None:
        age = datetime.now() - progress.locked_at
        if age < timedelta(minutes=stale_threshold_min):
            return False
    progress.locked_by = run_id
    progress.locked_at = datetime.now()
    _save_progress(progress_dir, progress)
    return True

def release_lock(progress_dir: Path) -> None:
    progress = _load_or_create_progress(progress_dir)
    progress.locked_by = None
    progress.locked_at = None
    _save_progress(progress_dir, progress)

def detect_stale_running(progress: Progress, *, timeout_min: int = 15) -> list[SubtaskProgress]:
    stale = []
    cutoff = datetime.now() - timedelta(minutes=timeout_min)
    for st in progress.subtasks:
        if st.status == "running" and st.started_at is not None:
            if st.started_at < cutoff:
                stale.append(st)
    return stale
