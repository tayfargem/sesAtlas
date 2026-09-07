"""In-process progress tracking for long-running synchronous operations.

Heavy endpoints (benchmark runs, bulk enrollment) stay synchronous but register
themselves here so clients can poll ``GET /v1/jobs/active`` and render a live
progress bar while the request is in flight.
"""

from __future__ import annotations

import threading
import time
from typing import Any


class JobBusyError(RuntimeError):
    """Raised when a second heavy operation starts while one is already running."""


class JobHandle:
    """Mutable progress record for the currently running operation."""

    def __init__(self, kind: str, total: int, current: str = ""):
        self.kind = kind
        self.total = max(int(total), 0)
        self.done = 0
        self.current = current
        self.errors = 0
        self.error: str | None = None
        self.started_at = time.monotonic()
        self.last_tick = self.started_at
        self._lock = threading.Lock()

    def update(self, done: int | None = None, total: int | None = None, current: str = "") -> None:
        with self._lock:
            if done is not None:
                self.done = max(int(done), 0)
            if total is not None:
                self.total = max(int(total), 0)
            if current:
                self.current = current
            self.last_tick = time.monotonic()

    def advance(self, current: str = "", error: bool = False) -> None:
        with self._lock:
            self.done += 1
            if current:
                self.current = current
            if error:
                self.errors += 1
            self.last_tick = time.monotonic()

    def fail(self, message: str) -> None:
        with self._lock:
            self.error = message
            self.last_tick = time.monotonic()

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            moment = time.monotonic()
            elapsed = max(0.0, moment - self.started_at)
            age = max(0.0, moment - self.last_tick)
            return {
                "active": True,
                "kind": self.kind,
                "total": self.total,
                "done": min(self.done, self.total),
                "percent": round(100.0 * self.done / self.total, 1) if self.total else 0.0,
                "currentFile": self.current,
                "errors": self.errors,
                "error": self.error,
                "elapsedSeconds": round(elapsed, 1),
                "lastUpdateAgeSeconds": round(age, 1),
            }


class JobManager:
    """Single-slot registry of the currently running heavy operation."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._handle: JobHandle | None = None

    def begin(self, kind: str, total: int, current: str = "") -> JobHandle:
        with self._lock:
            if self._handle is not None:
                raise JobBusyError(
                    f"'{self._handle.kind}' is already running; wait for it to finish"
                )
            handle = JobHandle(kind, total, current)
            self._handle = handle
            return handle

    def finish(self) -> None:
        with self._lock:
            self._handle = None

    def snapshot(self) -> dict[str, Any] | None:
        with self._lock:
            handle = self._handle
        return handle.snapshot() if handle is not None else None
