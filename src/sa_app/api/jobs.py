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

Several jobs may run at once: up to ``max_writer_jobs`` catalog writers (benchmarks or
enrollments) plus up to ``max_shared_jobs`` shared one-shot jobs (analysis, TTS, STT). A
writer beyond the writer cap, or a shared job beyond the shared cap, is refused with
:class:`JobBusyError` or :class:`JobLimitError`.
"""

from __future__ import annotations

import json
import threading
import time
import uuid
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any

from sa_core.utils.request_context import request_id_context

from .persistent_jobs import JobStore


class JobBusyError(RuntimeError):
    """Raised when a second catalog writer starts while one is already running."""


class JobLimitError(RuntimeError):
    """Raised when a shared job would exceed the concurrent one-shot cap."""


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
        job_class: str = "shared",
    ):
        self.job_id = job_id or uuid.uuid4().hex
        self.request_id = request_id
        self._store = store
        self.kind = kind
        self.job_class = job_class
        self.total = max(int(total), 0)
        self.done = 0
        self.current = current
        self.phase = phase
        self.current_audio_url: str | None = None
        self.controllable = controllable
        self.errors = 0
        self.error: str | None = None
        self._result: Any = None
        self._config: dict[str, Any] | None = None
        self.started_at = time.monotonic()
        self.last_tick = self.started_at
        self.state = "running"
        self.paused = False
        self.cancelled = False
        self.owner_ident = threading.get_ident()
        self._lock = threading.Lock()
        self._condition = threading.Condition(self._lock)
        # True while the owning thread is parked inside checkpoint() with the
        # job paused — the only moment a catalog mutation may safely run
        # around a paused benchmark.
        self._yielded = False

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

    def set_config(self, config: dict[str, Any]) -> None:
        """Persist the JSON-safe launch parameters this job was started with.

        Re-run and edit flows read the configuration back from the durable
        snapshot, so a run started from a form can be relaunched unchanged or
        taken back into its form after it has reached a terminal state.
        """

        json.dumps(config, ensure_ascii=False)
        with self._lock:
            self._config = config
            self.last_tick = time.monotonic()
        self._persist()

    def complete(self) -> None:
        with self._condition:
            if self.state not in {"completed", "failed", "cancelled"}:
                self.state = "failed" if self.error else "completed"
            self.last_tick = time.monotonic()
        self._persist()

    def mark_queued(self) -> None:
        """Mark the job as waiting for an inference worker (pool saturated).

        Called by the warm-worker pool while it blocks on a permit. The job
        reports ``queued`` instead of ``running`` so the operator can tell the
        difference between "executing" and "waiting for a slot".
        """
        with self._lock:
            if self.state == "running":
                self.state = "queued"
                self.last_tick = time.monotonic()
        self._persist()

    def mark_running(self) -> None:
        """Transition out of the queued state once a worker has been acquired."""
        with self._lock:
            if self.state == "queued":
                self.state = "running"
                self.last_tick = time.monotonic()
            # A pause that arrived while queued takes effect now.
            if self.paused and self.state == "running":
                self.state = "paused"
        self._persist()

    def pause(self) -> None:
        with self._condition:
            if self.state == "running":
                self.state = "paused"
                self.paused = True
            elif self.state == "queued":
                # Cannot pause a job that has not started; remember the request
                # so it takes effect the moment a worker is acquired.
                self.paused = True
            self.last_tick = time.monotonic()
            self._condition.notify_all()
        self._persist()

    def resume(self) -> None:
        with self._condition:
            if self.state == "paused":
                self.state = "running"
                self.paused = False
            elif self.state == "queued":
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
        While parked here with the job paused, ``_yielded`` is set so a catalog
        mutation holding the pause knows the owning thread is truly out of the
        inference loop (see :meth:`wait_yielded`).
        """
        with self._condition:
            while not self.cancelled and self.paused:
                if not self._yielded:
                    self._yielded = True
                    self._condition.notify_all()
                self._condition.wait(timeout=0.25)
            self._yielded = False
            if self.cancelled:
                raise JobCancelledError("Job was stopped")

    def wait_yielded(self, timeout: float) -> bool:
        """Wait until the owning thread is parked in :meth:`checkpoint`.

        Returns ``True`` once the job is paused *and* its worker thread has
        reached a checkpoint, ``False`` on timeout or when the job left the
        paused state without yielding (resumed, cancelled or finished).
        """
        deadline = time.monotonic() + max(timeout, 0.0)
        with self._condition:
            while not self._yielded and self.paused and not self.cancelled:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return False
                self._condition.wait(timeout=min(remaining, 0.25))
            return self._yielded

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
                "jobClass": self.job_class,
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
                **({"config": self._config} if self._config is not None else {}),
                **({"result": self._result} if self._result is not None else {}),
            }


# Kinds that write the catalog and must never overlap: a benchmark measures
# the catalog as it is and an enrollment writes references and the index.
# ``begin`` infers the class from the kind so a caller that forgets the
# explicit ``job_class`` cannot silently schedule a writer as shared.
_WRITER_KINDS = frozenset({"benchmark", "enroll"})


class JobManager:
    """Registry of concurrently running jobs.

    Up to ``max_writer_jobs`` catalog *writer* jobs (benchmarks or enrollments)
    run concurrently alongside up to ``max_shared_jobs`` *shared* one-shot jobs
    (analysis, TTS, STT). A writer beyond the writer cap is refused with
    :class:`JobBusyError`; a shared job beyond the shared cap with
    :class:`JobLimitError`.

    Slots are watched lazily: ``begin`` and the snapshot readers first
    release a handle whose owning thread has died, so a worker lost mid-job
    (a hard crash or a code path that skipped ``finish``) wedges its slot
    only until the next heavy request or progress poll instead of until
    restart.
    """

    def __init__(
        self,
        store: JobStore | None = None,
        *,
        max_shared_jobs: int = 8,
        max_writer_jobs: int = 4,
    ) -> None:
        self._lock = threading.Lock()
        self._handles: dict[str, JobHandle] = {}
        self._store = store
        self._max_shared_jobs = max(1, int(max_shared_jobs))
        self._max_writer_jobs = max(1, int(max_writer_jobs))
        self._executor: ThreadPoolExecutor | None = None

    @property
    def max_shared_jobs(self) -> int:
        with self._lock:
            return self._max_shared_jobs

    @property
    def max_writer_jobs(self) -> int:
        with self._lock:
            return self._max_writer_jobs

    def set_limits(
        self,
        *,
        max_shared_jobs: int | None = None,
        max_writer_jobs: int | None = None,
    ) -> None:
        """Update concurrency ceilings in-place without dropping active jobs."""
        with self._lock:
            if max_shared_jobs is not None:
                self._max_shared_jobs = max(1, int(max_shared_jobs))
            if max_writer_jobs is not None:
                self._max_writer_jobs = max(1, int(max_writer_jobs))

    def submit(self, fn: Callable[..., Any], *args: Any, **kwargs: Any) -> Future[Any]:
        """Submit a background job callable to the dedicated job worker pool."""
        with self._lock:
            if self._executor is None:
                self._executor = ThreadPoolExecutor(
                    max_workers=32,
                    thread_name_prefix="sa-job",
                )
            executor = self._executor
        return executor.submit(fn, *args, **kwargs)

    def shutdown(self, *, wait: bool = False) -> None:
        """Shut down the dedicated job worker pool if initialized."""
        with self._lock:
            executor = self._executor
            self._executor = None
        if executor is not None:
            executor.shutdown(wait=wait)

    def _release_if_wedged(self) -> None:
        with self._lock:
            wedged = [
                handle
                for handle in self._handles.values()
                if not any(thread.ident == handle.owner_ident for thread in threading.enumerate())
            ]
            for handle in wedged:
                self._handles.pop(handle.job_id, None)
        for handle in wedged:
            handle.fail("Job was wedged by a dead worker thread and has been released")
            handle.complete()

    def _primary(self) -> JobHandle | None:
        """The job legacy single-slot consumers see: the writer, else the newest."""
        handles = list(self._handles.values())
        if not handles:
            return None
        for handle in handles:
            if handle.job_class == "writer":
                return handle
        return max(handles, key=lambda item: item.started_at)

    def writer_handles(self) -> list[JobHandle]:
        """All running catalog-writer jobs (benchmarks and enrollments)."""
        self._release_if_wedged()
        with self._lock:
            return sorted(
                (handle for handle in self._handles.values() if handle.job_class == "writer"),
                key=lambda item: item.started_at,
            )

    def begin(
        self,
        kind: str,
        total: int,
        current: str = "",
        phase: str = "",
        controllable: bool = False,
        request_id: str = "-",
        job_class: str | None = None,
    ) -> JobHandle:
        if job_class is None:
            job_class = "writer" if kind in _WRITER_KINDS else "shared"
        if job_class not in {"writer", "shared"}:
            raise ValueError(f"Unknown job class: {job_class}")
        self._release_if_wedged()
        with self._lock:
            if job_class == "writer":
                writers = [
                    handle for handle in self._handles.values() if handle.job_class == "writer"
                ]
                if len(writers) >= self._max_writer_jobs:
                    writer = writers[0]
                    raise JobBusyError(f"'{writer.kind}' is already running; wait for it to finish")
            if job_class == "shared":
                running = sum(
                    1 for handle in self._handles.values() if handle.job_class == "shared"
                )
                if running >= self._max_shared_jobs:
                    raise JobLimitError(
                        f"{running} one-shot jobs are already running; wait for one to finish"
                    )
            handle = JobHandle(
                kind,
                total,
                current,
                phase,
                controllable,
                request_id=request_id if request_id != "-" else request_id_context.get(),
                store=self._store,
                job_class=job_class,
            )
            self._handles[handle.job_id] = handle
            handle._persist()
            return handle

    def finish(self, job_id: str | None = None) -> None:
        with self._lock:
            handle = self._handles.get(job_id) if job_id is not None else self._primary()
            if handle is not None:
                self._handles.pop(handle.job_id, None)
        if handle is not None:
            handle.complete()

    def get(self, job_id: str) -> dict[str, Any] | None:
        """Snapshot of one running job; ``None`` when it is not active."""
        self._release_if_wedged()
        with self._lock:
            handle = self._handles.get(job_id)
        return handle.snapshot() if handle is not None else None

    def pause(self, job_id: str | None = None) -> bool:
        with self._lock:
            handle = self._handles.get(job_id) if job_id is not None else self._primary()
            if handle is None:
                return False
            handle.pause()
            return True

    def resume(self, job_id: str | None = None) -> bool:
        with self._lock:
            handle = self._handles.get(job_id) if job_id is not None else self._primary()
            if handle is None:
                return False
            handle.resume()
            return True

    def stop(self, job_id: str | None = None) -> bool:
        with self._lock:
            handle = self._handles.get(job_id) if job_id is not None else self._primary()
            if handle is None:
                return False
            handle.stop()
            return True

    def snapshot(self) -> dict[str, Any] | None:
        self._release_if_wedged()
        with self._lock:
            handle = self._primary()
        return handle.snapshot() if handle is not None else None

    def snapshots(self) -> list[dict[str, Any]]:
        """Snapshots of every running job; writers come first, then age."""
        self._release_if_wedged()
        with self._lock:
            handles = sorted(
                self._handles.values(),
                key=lambda item: (item.job_class != "writer", item.started_at),
            )
        return [handle.snapshot() for handle in handles]
