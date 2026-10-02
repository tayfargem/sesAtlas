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
import sys
from pathlib import Path
from typing import Any

import numpy as np

from sa_app.config import ApplicationConfig
from sa_app.orchestration.services import ApplicationServices, create_services
from sa_core.exceptions import InvalidAudioError, ModelUnavailableError
from sa_core.utils.request_context import request_id_context

from .serializers import processing_payload, serialize, transcription_payload


def run_operation(
    operation: str,
    runtime: ApplicationServices,
    path: str | Path,
    *,
    metric: str | None = None,
    speaker_id: str | None = None,
    filename: str | None = None,
    include_embedding: bool = False,
) -> dict[str, Any]:
    """Run one analysis operation and return a JSON-safe response payload.

    Shared by the inline executor (in-process) and the subprocess worker so both
    modes produce byte-for-byte identical payloads.
    """
    if isinstance(path, str):
        path = Path(path)
    if operation == "identify_metrics":
        results = runtime.pipeline.identify_metrics(path, ["hybrid", "cosine", "l2", "hamming"])
        return {"results": serialize(results)}
    if operation == "identify":
        result = runtime.pipeline.process(path, metric)
        if len(result.speakers) != 1:
            raise InvalidAudioError(
                "Identify expects one speaker stream; use /v1/process for multi-speaker audio"
            )
        return serialize(result.speakers[0])
    if operation == "verify":
        if not speaker_id:
            raise ValueError("speakerId is required for verification")
        return serialize(runtime.pipeline.verify(path, speaker_id, metric))
    if operation == "process":
        result = runtime.pipeline.process(path, metric)
        emotion = runtime.emotion.analyze_audio(path) if runtime.emotion else None
        return processing_payload(result, emotion)
    if operation == "diarize":
        return {"segments": serialize(runtime.pipeline.diarize(path))}
    if operation == "emotion":
        if runtime.emotion is None:
            raise ModelUnavailableError("Emotion analysis is disabled")
        return serialize(runtime.emotion.analyze_audio(path))
    if operation == "transcribe":
        if runtime.transcription is None:
            raise ModelUnavailableError("Speech-to-text is disabled")
        stt_result, artifacts = runtime.transcription.transcribe(path, filename or "audio")
        return transcription_payload(stt_result, artifacts)
    if operation == "embed":
        vector = runtime.pipeline.embed_file(path)
        payload: dict[str, Any] = {
            "embeddingModel": runtime.embedder.model_key,
            "dimension": int(vector.size),
            "normalized": True,
        }
        if include_embedding:
            payload["embedding"] = vector.tolist()
        return payload
    raise ValueError(f"Unsupported operation: {operation}")


def _json_default(value: Any) -> Any:
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, np.floating):
        return float(value)
    if isinstance(value, np.ndarray):
        return value.tolist()
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


def _write_line(payload: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(payload, default=_json_default) + "\n")
    sys.stdout.flush()


def _serve_one(runtime: ApplicationServices, line: str) -> dict[str, Any]:
    try:
        envelope = json.loads(line)
        request_id_context.set(str(envelope.get("requestId") or ""))
        payload = run_operation(
            envelope["operation"],
            runtime,
            envelope["path"],
            metric=envelope.get("metric"),
            speaker_id=envelope.get("speakerId"),
            filename=envelope.get("filename"),
            include_embedding=bool(envelope.get("includeEmbedding", False)),
        )
        return {"ok": True, "payload": payload}
    except Exception as exc:  # noqa: BLE001 - the parent maps every failure mode
        return {
            "ok": False,
            "error": {
                "type": type(exc).__name__,
                "message": str(exc),
                "diagnostics": getattr(exc, "diagnostics", None),
            },
        }


def main(argv: list[str] | None = None) -> int:
    """Serve newline-JSON requests against one config snapshot until stdin EOF."""
    faulthandler.enable()
    parser = argparse.ArgumentParser(description="SesAtlas isolated inference worker")
    parser.add_argument("--config", required=True, help="Path to the config snapshot JSON")
    args = parser.parse_args(argv)
    envelope = json.loads(Path(args.config).read_text(encoding="utf-8"))
    config = ApplicationConfig.model_validate(envelope["config"])
    request_id_context.set(str(envelope.get("requestId") or ""))
    runtime = create_services(config)
    try:
        for line in sys.stdin:
            stripped = line.strip()
            if stripped:
                _write_line(_serve_one(runtime, stripped))
    finally:
        runtime.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
