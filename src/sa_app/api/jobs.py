"""In-process progress tracking for long-running synchronous operations.

Heavy endpoints (benchmark runs, bulk enrollment) stay synchronous but register
themselves here so clients can poll ``GET /v1/jobs/active`` and render a live
progress bar while the request is in flight. ``currentAudioUrl`` carries a
playable URL for the item named by ``currentFile`` when the running operation
knows one, so the progress card can offer a listen control for the recording
under processing. A running job can be paused,
resumed, or stopped at the next :meth:`JobHandle.checkpoint` via the
``POST /v1/jobs/pause|resume|stop`` endpoints. ``phase`` names the unit
``done``/``total`` count (for example ``upload`` then ``enroll``) so clients
can label each stage instead of showing a percentage that jumps when the unit
changes. ``controllable`` is true only for jobs whose loop calls
:meth:`JobHandle.checkpoint`, so clients never offer pause/stop controls for an
operation that cannot act on them.
"""

from __future__ import annotations

import json
import threading
import time
import uuid
from typing import Any

from sa_core.utils.request_context import request_id_context

from .persistent_jobs import JobStore


class JobBusyError(RuntimeError):
    """Raised when a second heavy operation starts while one is already running."""


class JobCancelledError(RuntimeError):
    """Raised at the next progress checkpoint when a job is stopped.

    The owning endpoint lets it bubble up and the API maps it to ``409``
    with ``error: JOB_CANCELLED`` so clients can distinguish a user-initiated
    stop from a failure.
    """


class JobHandle:
    """Mutable progress record for the currently running operation."""

    def __init__(
        self,
        kind: str,
        total: int,
        current: str = "",
        phase: str = "",
        controllable: bool = False,
        job_id: str | None = None,
        request_id: str = "-",
        store: JobStore | None = None,
    ):
        self.job_id = job_id or uuid.uuid4().hex
        self.request_id = request_id
        self._store = store
        self.kind = kind
        self.total = max(int(total), 0)
        self.done = 0
        self.current = current
        self.phase = phase
        self.current_audio_url: str | None = None
        self.controllable = controllable
        self.errors = 0
        self.error: str | None = None
        self._result: Any = None
        self.started_at = time.monotonic()
        self.last_tick = self.started_at
        self.state = "running"
        self.paused = False
        self.cancelled = False
        self.owner_ident = threading.get_ident()
        self._lock = threading.Lock()
        self._condition = threading.Condition(self._lock)

    def claim_ownership(self) -> None:
        """
        Claim ownership of this job handle by setting the owner thread ID.
        If already owned by the current thread, this is a no-op.
        """
        if threading.get_ident() != self.owner_ident:
            self.owner_ident = threading.get_ident()

    def _persist(self) -> None:
        if self._store is not None:
            self._store.save(self.job_id, self.request_id, self.kind, self.snapshot())

    def update(
        self,
        done: int | None = None,
        total: int | None = None,
        current: str = "",
        phase: str | None = None,
        audio_url: str | None = None,
    ) -> None:
        """Update progress in place.

        ``total`` and ``phase`` describe the unit ``done`` counts, so a job that
        uploads files before enrolling speakers can switch units without the
        rendered percentage jumping backwards. ``audio_url`` is the playable
        URL for ``current``; ``None`` leaves the previous URL (a job that moves
        between phases without file items keeps its last playable file) and an
        empty string clears it.
        """
        with self._lock:
            if done is not None:
                self.done = max(int(done), 0)
            if total is not None:
                self.total = max(int(total), 0)
            if current:
                self.current = current
            if phase is not None:
                self.phase = phase
            if audio_url is not None:
                self.current_audio_url = audio_url or None
            self.last_tick = time.monotonic()
        self._persist()

    def advance(
        self,
        current: str = "",
        error: bool = False,
        audio_url: str | None = None,
    ) -> None:
        with self._lock:
            self.done += 1
            if current:
                self.current = current
            if audio_url is not None:
                self.current_audio_url = audio_url or None
            if error:
                self.errors += 1
            self.last_tick = time.monotonic()
        self._persist()

    def fail(self, message: str) -> None:
        with self._lock:
            self.error = message
            self.last_tick = time.monotonic()
        self._persist()

    def set_result(self, result: Any) -> None:
        """Persist a JSON-safe operation result for durable job consumers."""

        json.dumps(result, ensure_ascii=False)
        with self._lock:
            self._result = result
            self.last_tick = time.monotonic()
        self._persist()

    def complete(self) -> None:
        with self._condition:
            if self.state not in {"completed", "failed", "cancelled"}:
                self.state = "failed" if self.error else "completed"
            self.last_tick = time.monotonic()
        self._persist()

    def pause(self) -> None:
        with self._condition:
            if self.state == "running":
                self.state = "paused"
                self.paused = True
            self.last_tick = time.monotonic()
            self._condition.notify_all()
        self._persist()

    def resume(self) -> None:
        with self._condition:
            if self.state == "paused":
                self.state = "running"
                self.paused = False
            self.last_tick = time.monotonic()
            self._condition.notify_all()
        self._persist()

    def stop(self) -> None:
        with self._condition:
            if not self.cancelled:
                self.state = "cancelled"
                self.cancelled = True
            self.last_tick = time.monotonic()
            self._condition.notify_all()
        self._persist()

    def checkpoint(self) -> None:
        """Block while paused; raise :class:`JobCancelledError` when stopped.

        Heavy loops call this between items so pause/resume/stop take effect
        at item boundaries. Called from the request's own worker thread, so the
        pause state blocks only that thread until it is resumed or stopped.
        """
        with self._condition:
            while not self.cancelled and self.paused:
                self._condition.wait(timeout=0.25)
            if self.cancelled:
                raise JobCancelledError("Job was stopped")

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            moment = time.monotonic()
            elapsed = max(0.0, moment - self.started_at)
            age = max(0.0, moment - self.last_tick)
            return {
                "active": True,
                "jobId": self.job_id,
                "requestId": self.request_id,
                "kind": self.kind,
                "state": self.state,
                "paused": self.paused,
                "phase": self.phase,
                "controllable": self.controllable,
                "total": self.total,
                "done": min(self.done, self.total),
                "percent": (
                    round(100.0 * min(self.done, self.total) / self.total, 1) if self.total else 0.0
                ),
                "currentFile": self.current,
                **({"currentAudioUrl": self.current_audio_url} if self.current_audio_url else {}),
                "errors": self.errors,
                "error": self.error,
                "elapsedSeconds": round(elapsed, 1),
                "lastUpdateAgeSeconds": round(age, 1),
                **({"result": self._result} if self._result is not None else {}),
            }


class JobManager:
    """Single-slot registry of the currently running heavy operation.

    The slot is watched lazily: ``begin`` and ``snapshot`` first release a
    handle whose owning thread has died, so a worker lost mid-job (a hard
    crash or a code path that skipped ``finish``) wedges the slot only until
    the next heavy request or progress poll instead of until restart.
    """

    def __init__(self, store: JobStore | None = None) -> None:
        self._lock = threading.Lock()
        self._handle: JobHandle | None = None
        self._store = store

    def _release_if_wedged(self) -> None:
        with self._lock:
            handle = self._handle
            if handle is None or any(
                thread.ident == handle.owner_ident for thread in threading.enumerate()
            ):
                return
            self._handle = None
        handle.fail("Job was wedged by a dead worker thread and has been released")
        handle.complete()

    def begin(
        self,
        kind: str,
        total: int,
        current: str = "",
        phase: str = "",
        controllable: bool = False,
        request_id: str = "-",
    ) -> JobHandle:
        self._release_if_wedged()
        with self._lock:
            if self._handle is not None:
                raise JobBusyError(
                    f"'{self._handle.kind}' is already running; wait for it to finish"
                )
            handle = JobHandle(
                kind,
                total,
                current,
                phase,
                controllable,
                request_id=request_id if request_id != "-" else request_id_context.get(),
                store=self._store,
            )
            self._handle = handle
            handle._persist()
            return handle

    def finish(self) -> None:
        with self._lock:
            handle = self._handle
            self._handle = None
        if handle is not None:
            handle.complete()

    def pause(self, job_id: str | None = None) -> bool:
        with self._lock:
            handle = self._handle
            if handle is None or (job_id is not None and handle.job_id != job_id):
                return False
            handle.pause()
            return True

    def resume(self, job_id: str | None = None) -> bool:
        with self._lock:
            handle = self._handle
            if handle is None or (job_id is not None and handle.job_id != job_id):
                return False
            handle.resume()
            return True

    def stop(self, job_id: str | None = None) -> bool:
        with self._lock:
            handle = self._handle
            if handle is None or (job_id is not None and handle.job_id != job_id):
                return False
            handle.stop()
            return True

    def snapshot(self) -> dict[str, Any] | None:
        self._release_if_wedged()
        with self._lock:
            handle = self._handle
        return handle.snapshot() if handle is not None else None
