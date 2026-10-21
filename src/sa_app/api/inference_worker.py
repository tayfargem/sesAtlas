"""Headless inference worker run as a supervised child process by the API server.

The API process never runs native model code for analysis calls:
``api.inference_executor.SubprocessExecutor`` (the ``api.inference_executor``
config, which is the default) spawns this module with a JSON config snapshot.
The worker rebuilds the application services from that snapshot **once** and
then serves newline-delimited JSON requests on stdin with newline-delimited
JSON outcomes on stdout, so one warm child answers many requests without
paying a model load per request. Each outcome is either
``{"ok": true, "payload": ...}`` or ``{"ok": false, "error": ...}``; a failed
request never ends the loop, only stdin EOF (or process death) does.

The protocol channel is isolated at startup (:func:`isolate_protocol_channel`):
the child's real stdout (fd 1) is rerouted to stderr and the protocol is
served on a duplicate of the original pipe, so third-party libraries that
print to stdout can never interleave with protocol frames.

A segfault or CUDA abort here can only kill this child process — never the API
worker that spawned it. ``faulthandler`` is enabled so a native crash still
reports the Python-level stack on stderr, which the parent captures.

The module deliberately imports only the pipeline factory and serializers; it
must stay importable without constructing the FastAPI application.
"""

from __future__ import annotations

import argparse
import faulthandler
import json
import os
import sys
import tempfile
import uuid
from dataclasses import asdict, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, TextIO

import numpy as np
import soundfile as sf

from sa_app.config import ApplicationConfig
from sa_app.orchestration.services import ApplicationServices, create_services
from sa_core.exceptions import (
    EnrollmentValidationError,
    InvalidAudioError,
    ModelUnavailableError,
)
from sa_core.utils.request_context import request_id_context
from sa_core.utils.speaker_ids import generate_unique_speaker_id
from sa_speaker.enrollment import (
    analyze_gsm_folder,
    analyze_named_gsm_folder,
    serialize_gsm_report,
    write_gsm_csv_report,
)

from .serializers import (
    processing_payload,
    serialize,
    synthesis_payload,
    transcription_payload,
)


def run_operation(*args, **kwargs):
    """Run one analysis operation and return a JSON-safe response payload.

    Thin wrapper around the per-family dispatch table in
    ``sa_app.api.operations``. Shared by the inline executor (in-process) and
    the subprocess worker so both modes produce byte-for-byte identical
    payloads.
    """
    from sa_app.api.operations import run_operation as _run_operation

    return _run_operation(*args, **kwargs)


def _json_default(value: Any) -> Any:
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, np.floating):
        return float(value)
    if isinstance(value, np.ndarray):
        return value.tolist()
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


def _write_line(handle: TextIO, payload: dict[str, Any]) -> None:
    handle.write(json.dumps(payload, default=_json_default) + "\n")
    handle.flush()


def isolate_protocol_channel() -> TextIO:
    """Reserve stdout for the newline-JSON protocol and reroute stray prints.

    Third-party libraries reached during model loads (funasr and friends)
    print notices to file descriptor 1 — the very pipe that carries the
    request/response protocol to the parent. One stray line desynchronizes
    every later request and can answer a request with the previous request's
    payload. The fix is channel isolation: duplicate the protocol pipe onto a
    private handle, then point fd 1 at stderr, so library output (written via
    ``sys.stdout`` or the raw descriptor) can only ever land in the log the
    parent already captures.
    """
    protocol = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)
    return protocol


def _error_envelope(exc: Exception) -> dict[str, Any]:
    return {
        "ok": False,
        "error": {
            "type": type(exc).__name__,
            "message": str(exc),
            "diagnostics": getattr(exc, "diagnostics", None),
            "code": getattr(exc, "code", None),
            "reason": getattr(exc, "reason", None),
        },
    }


def _serve_one(runtime: ApplicationServices, line: str, protocol: TextIO | None = None) -> dict[str, Any]:
    try:
        envelope = json.loads(line)
        request_id_context.set(str(envelope.get("requestId") or ""))
        progress_cb = None
        if protocol is not None:
            def _emit_progress(done: int, total: int, current: str, phase: str) -> None:
                _write_line(protocol, {
                    "__progress__": True,
                    "done": done,
                    "total": total,
                    "current": current,
                    "phase": phase,
                })

            progress_cb = _emit_progress
        payload = run_operation(
            envelope["operation"],
            runtime,
            envelope["path"],
            metric=envelope.get("metric"),
            speaker_id=envelope.get("speakerId"),
            filename=envelope.get("filename"),
            include_embedding=bool(envelope.get("includeEmbedding", False)),
            text=envelope.get("text"),
            paths=envelope.get("paths"),
            display_name=envelope.get("displayName"),
            mode=envelope.get("mode"),
            speaker_label=envelope.get("speakerLabel"),
            directory=envelope.get("directory"),
            csv_output=envelope.get("csvOutput"),
            source_id=envelope.get("sourceId"),
            payload=envelope.get("payload"),
            recording_id=envelope.get("recordingId"),
            progress_cb=progress_cb,
        )
        return {"ok": True, "payload": payload}
    except Exception as exc:  # noqa: BLE001 - the parent maps every failure mode
        return _error_envelope(exc)


def main(argv: list[str] | None = None) -> int:
    """Serve newline-JSON requests against one config snapshot until stdin EOF."""
    faulthandler.enable()
    parser = argparse.ArgumentParser(description="SesAtlas isolated inference worker")
    parser.add_argument("--config", required=True, help="Path to the config snapshot JSON")
    args = parser.parse_args(argv)
    protocol = isolate_protocol_channel()
    envelope = json.loads(Path(args.config).read_text(encoding="utf-8"))
    config = ApplicationConfig.model_validate(envelope["config"])
    request_id_context.set(str(envelope.get("requestId") or ""))
    try:
        runtime = create_services(config)
    except Exception as exc:  # noqa: BLE001 - reported through the protocol, not a crash
        # A boot failure (for example an unavailable model backend) is a
        # domain error, not a worker crash: report it on the protocol channel
        # so the parent maps it to the typed exception instead of a 503
        # INFERENCE_CRASH with a recycled worker.
        _write_line(protocol, _error_envelope(exc))
        return 1
    try:
        for line in sys.stdin:
            stripped = line.strip()
            if stripped:
                _write_line(protocol, _serve_one(runtime, stripped, protocol))
    finally:
        runtime.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
