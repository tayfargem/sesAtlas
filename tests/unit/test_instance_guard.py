"""Unit tests for the single-instance guard over the API data directory."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from sa_app.api.instance_guard import InstanceGuard, process_alive


def _sleeper() -> subprocess.Popen:
    return subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])


def test_process_alive_tracks_a_real_process():
    worker = _sleeper()
    try:
        assert process_alive(worker.pid) is True
    finally:
        worker.kill()
        worker.wait()
    assert process_alive(worker.pid) is False


def test_process_alive_rejects_invalid_pids():
    assert process_alive(0) is False
    assert process_alive(-1) is False


def test_guard_refuses_to_start_against_a_live_instance(tmp_path: Path):
    worker = _sleeper()
    try:
        claim = tmp_path / "api-instance.json"
        claim.write_text(json.dumps({"pid": worker.pid}))
        with pytest.raises(RuntimeError, match="single-process"):
            InstanceGuard(claim).acquire()
    finally:
        worker.kill()
        worker.wait()


def test_guard_is_reentrant_within_one_process(tmp_path: Path):
    guard = InstanceGuard(tmp_path / "api-instance.json")
    guard.acquire()
    guard.acquire()  # module import + create_app in the same process
    guard.release()


def test_guard_allows_the_next_instance_after_release(tmp_path: Path):
    claim = tmp_path / "api-instance.json"
    first = InstanceGuard(claim)
    first.acquire()
    first.release()
    assert not claim.exists()

    second = InstanceGuard(claim)
    second.acquire()
    second.release()


def test_guard_reclaims_a_stale_claim_from_a_dead_process(tmp_path: Path):
    worker = _sleeper()
    worker.kill()
    worker.wait()
    claim = tmp_path / "api-instance.json"
    claim.write_text(json.dumps({"pid": worker.pid}))
    guard = InstanceGuard(claim)
    guard.acquire()
    guard.release()


def test_guard_ignores_a_corrupt_claim_file(tmp_path: Path):
    claim = tmp_path / "api-instance.json"
    claim.write_text("not json at all")

    guard = InstanceGuard(claim)
    guard.acquire()
    guard.release()


def test_guard_loses_cleanly_when_another_starter_wins_the_reclaim(
    tmp_path: Path, monkeypatch
):
    """B23 regression guard: reclaiming a stale claim must verify it still
    owns the file afterwards. Losing the race to another starter must refuse
    startup, not silently overwrite the winner's claim."""
    worker = _sleeper()
    try:
        claim = tmp_path / "api-instance.json"
        claim.write_text(json.dumps({"pid": 999_999_999}))  # stale owner
        guard = InstanceGuard(claim)
        original = InstanceGuard._owner_pid
        checks = {"count": 0}

        def racing_owner(self):
            checks["count"] += 1
            if checks["count"] == 1:
                # The first check still sees the stale owner...
                return original(self)
            # ...but by the next read another starter has won the claim.
            claim.write_text(json.dumps({"pid": worker.pid}))
            return original(self)

        monkeypatch.setattr(InstanceGuard, "_owner_pid", racing_owner)

        with pytest.raises(RuntimeError, match="single-process"):
            guard.acquire()

        # The winner's claim survives untouched.
        assert json.loads(claim.read_text())["pid"] == worker.pid
    finally:
        worker.kill()
        worker.wait()
