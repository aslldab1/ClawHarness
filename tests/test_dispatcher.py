"""Tests for engine.dispatcher module."""
from __future__ import annotations
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

import pytest

from engine.dispatcher import (
    detect_stale_running,
    get_next_action,
    release_lock,
    try_acquire_lock,
    _load_or_create_progress,
    _save_progress,
)
from engine.models import Progress, SubtaskProgress


class TestLock:
    """Tests for the lock acquisition and release mechanism."""

    def test_acquire_lock_on_empty(self, tmp_path: Path) -> None:
        """Acquiring a lock on a fresh (non-existent) progress file should succeed."""
        assert try_acquire_lock(tmp_path, run_id="run-1") is True
        progress = _load_or_create_progress(tmp_path)
        assert progress.locked_by == "run-1"
        assert progress.locked_at is not None

    def test_acquire_lock_fails_when_locked(self, tmp_path: Path) -> None:
        """A second lock attempt should fail when an active lock exists."""
        try_acquire_lock(tmp_path, run_id="run-1")
        assert try_acquire_lock(tmp_path, run_id="run-2") is False
        # Original lock holder unchanged
        progress = _load_or_create_progress(tmp_path)
        assert progress.locked_by == "run-1"

    def test_acquire_lock_takes_over_stale(self, tmp_path: Path) -> None:
        """A stale lock (20 min old) should be taken over with a 15 min threshold."""
        progress = Progress(issue=1, phase="new")
        progress.locked_by = "run-old"
        progress.locked_at = datetime.now() - timedelta(minutes=20)
        _save_progress(tmp_path, progress)

        assert try_acquire_lock(tmp_path, run_id="run-new", stale_threshold_min=15) is True
        updated = _load_or_create_progress(tmp_path)
        assert updated.locked_by == "run-new"

    def test_release_lock(self, tmp_path: Path) -> None:
        """Releasing a lock should clear locked_by and locked_at."""
        try_acquire_lock(tmp_path, run_id="run-1")
        release_lock(tmp_path)
        progress = _load_or_create_progress(tmp_path)
        assert progress.locked_by is None
        assert progress.locked_at is None


class TestGetNextAction:
    """Tests for the ACTION_MAP state machine lookup."""

    @pytest.mark.parametrize(
        ("label", "expected"),
        [
            ("harness:new", "plan"),
            ("harness:planning", "plan"),
            ("harness:plan-review", "wait"),
            ("harness:implementing", "implement"),
            ("harness:validating", "validate"),
            ("harness:human-review", "wait"),
            ("harness:done", None),
            ("harness:blocked", "wait"),
            ("harness:unknown", None),
        ],
    )
    def test_get_next_action(self, label: str, expected: str | None) -> None:
        assert get_next_action(label) == expected


class TestDetectStaleRunning:
    """Tests for stale subtask detection."""

    def test_detects_stale_subtask(self) -> None:
        """A subtask running for 20 minutes should be detected as stale (15 min threshold)."""
        st = SubtaskProgress(
            id="s1",
            status="running",
            started_at=datetime.now() - timedelta(minutes=20),
        )
        progress = Progress(issue=1, phase="implementing", subtasks=[st])
        stale = detect_stale_running(progress, timeout_min=15)
        assert len(stale) == 1
        assert stale[0].id == "s1"

    def test_no_stale_when_fresh(self) -> None:
        """A subtask running for only 5 minutes should not be stale."""
        st = SubtaskProgress(
            id="s1",
            status="running",
            started_at=datetime.now() - timedelta(minutes=5),
        )
        progress = Progress(issue=1, phase="implementing", subtasks=[st])
        stale = detect_stale_running(progress, timeout_min=15)
        assert len(stale) == 0

    def test_resets_stale_to_pending(self) -> None:
        """Stale subtasks can be reset to pending status."""
        st = SubtaskProgress(
            id="s1",
            status="running",
            started_at=datetime.now() - timedelta(minutes=20),
        )
        progress = Progress(issue=1, phase="implementing", subtasks=[st])
        stale = detect_stale_running(progress, timeout_min=15)
        assert len(stale) == 1

        # Reset stale subtasks to pending
        for s in stale:
            s.status = "pending"
            s.started_at = None

        # Verify no more stale subtasks
        stale_after = detect_stale_running(progress, timeout_min=15)
        assert len(stale_after) == 0
        assert progress.subtasks[0].status == "pending"
