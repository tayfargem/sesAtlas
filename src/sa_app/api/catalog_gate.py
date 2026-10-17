"""Gate catalog mutations against running catalog-writer jobs.

A catalog mutation (merge, auto-merge, bulk delete/restore, delete, purge,
reference removal, index rebuild) rewrites the speaker repository and the
search index. One-shot jobs that only read the catalog (identify, verify,
process, emotion) and the catalog-independent ones (TTS, STT) never block a
mutation — that permissiveness is an owner decision recorded in
``docs/plans/multi-job-scheduling.md``. The catalog *writer* jobs are the
hazard:

* an enrollment writes references and rebuilds the index, so a mutation
  alongside it would race on the same rows — refused fail-fast;
* a benchmark evaluates the catalog as it is, so a merge mid-run would change
  what it measures — refused unless the client explicitly accepts the risk
  with ``acceptBenchmarkRisk``, in which case the benchmark is paused at its
  next :meth:`~sa_app.api.jobs.JobHandle.checkpoint`, the mutation applied,
  and the benchmark resumed automatically.

Mutations are additionally serialized against each other, because two
concurrent HTTP mutations would race on the same repository rows exactly like
a mutation racing an enrollment.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import TypeVar

from .jobs import JobManager

T = TypeVar("T")


class CatalogBusyError(RuntimeError):
    """A catalog mutation cannot run alongside the active writer job.

    ``code`` distinguishes the two refusals clients must react to
    differently: ``BENCHMARK_ACTIVE`` (retry with the risk flag to pause the
    benchmark) and ``CATALOG_BUSY`` (wait for the writer to finish).
    """

    def __init__(self, message: str, *, code: str = "CATALOG_BUSY"):
        super().__init__(message)
        self.code = code


class CatalogGate:
    """Serialize catalog mutations and gate them against writer jobs."""

    def __init__(
        self,
        job_manager: JobManager,
        *,
        maintenance_timeout_seconds: float = 30.0,
    ) -> None:
        self._job_manager = job_manager
        self._maintenance_timeout_seconds = float(maintenance_timeout_seconds)
        self._mutation_lock = threading.Lock()

    def run(
        self,
        mutate: Callable[[], T],
        *,
        accept_benchmark_risk: bool = False,
    ) -> T:
        """Apply one catalog mutation under the writer-job gate."""
        with self._mutation_lock:
            writers = self._job_manager.writer_handles()
            if not writers:
                return mutate()
            non_benchmark = next((w for w in writers if w.kind != "benchmark"), None)
            if non_benchmark is not None:
                raise CatalogBusyError(
                    f"'{non_benchmark.kind}' (job {non_benchmark.job_id}) is writing the catalog; "
                    "wait for it to finish before changing speakers.",
                )
            if not accept_benchmark_risk:
                writer = writers[0]
                raise CatalogBusyError(
                    f"A benchmark run (job {writer.job_id}) is using the catalog; "
                    "merging or deleting speakers now would change what it measures. "
                    "Retry with acceptBenchmarkRisk=true to pause the benchmark, apply "
                    "the change and resume it automatically.",
                    code="BENCHMARK_ACTIVE",
                )
            for writer in writers:
                self._job_manager.pause(writer.job_id)
            try:
                # The benchmark never parking at a checkpoint — or being
                # resumed, cancelled or finished while we waited — only leaves
                # the catalog free to mutate when the writer slot is gone.
                for writer in writers:
                    timed_out = not writer.wait_yielded(self._maintenance_timeout_seconds)
                    if timed_out and self._job_manager.get(writer.job_id) is not None:
                        raise CatalogBusyError(
                            f"The benchmark (job {writer.job_id}) did not reach a "
                            f"pause checkpoint within "
                            f"{self._maintenance_timeout_seconds:g}s; the catalog "
                            "mutation was not applied.",
                        )
                return mutate()
            finally:
                for writer in writers:
                    self._job_manager.resume(writer.job_id)
