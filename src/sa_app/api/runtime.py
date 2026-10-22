"""Request-scoped runtime access shared by the JSON surface.

The request-id middleware opens one ``ServiceState`` lease per HTTP request
and parks it in the module-level ``request_lease`` context variable. Route
code reads the same runtime through :func:`current_services`, so a
configuration apply can never retire a runtime an in-flight request is still
using, while requests that never touch the runtime hold no lease at all.

The variable lives at module level because every request runs in its own
context: concurrent applications in one process each set and reset it inside
their own request contexts and cannot observe each other's holder.
"""

from __future__ import annotations

from contextvars import ContextVar
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any

from sa_app.api.inference_executor import (
    InferenceRequest,
    create_inference_executor,
)
from sa_app.api.jobs import JobManager
from sa_app.api.playback import PlaybackStore
from sa_app.orchestration.services import ApplicationServices

if TYPE_CHECKING:
    from sa_app.api.app import ServiceState

request_lease: ContextVar[dict[str, Any] | None] = ContextVar("request_lease", default=None)


def current_services(state: ServiceState) -> ApplicationServices:
    """Return this request's runtime, opening the lease on first use.

    Outside a request (background sweeps, direct calls) there is no holder,
    so the shared lazy runtime from ``state.get()`` is returned instead.
    """
    holder = request_lease.get()
    if holder is None:
        return state.get()
    runtime = holder.get("runtime")
    if runtime is None:
        manager = state.lease()
        runtime = manager.__enter__()
        holder.update(manager=manager, runtime=runtime)
    return runtime


def execute_request(
    state: ServiceState, request: InferenceRequest, handle: Any = None, progress_cb: Any = None
) -> dict[str, Any]:
    """Run one analysis request through the configured (isolated) executor."""
    executor = create_inference_executor(state.config, services=partial(current_services, state))
    return executor.run(request, config=state.config, handle=handle, progress_cb=progress_cb)


def run_inference(
    state: ServiceState, job_manager: JobManager, request: InferenceRequest
) -> dict[str, Any]:
    """Run one analysis request outside the API process when configured.

    Heavy native inference (sherpa-onnx / onnxruntime / ctranslate2) executes
    in a supervised child process by default so a segfault or CUDA abort can
    never take this API worker down mid-request. One-shot inference jobs are
    shared-class: several may run at once (bounded by
    ``api.max_concurrent_jobs`` and the warm-worker pool); only the catalog
    writers (benchmark, enrollment) are serialized against each other.
    """
    handle = job_manager.begin(
        "analysis", 0, "Ses analizi çalışıyor…", controllable=True, job_class="shared"
    )
    try:
        # A stop or pause issued while the request was queued takes effect
        # here; once the (single) inference call is running it runs to
        # completion, the same boundary every one-item job honors.
        handle.checkpoint()
        return execute_request(state, request, handle=handle)
    except Exception as exc:
        handle.fail(str(exc))
        raise
    finally:
        job_manager.finish(handle.job_id)


def with_playback(playback: PlaybackStore, payload: dict[str, Any], path: Path) -> dict[str, Any]:
    payload["playbackToken"] = playback.retain(path)
    return payload
