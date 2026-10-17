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


def run_operation(
    operation: str,
    runtime: ApplicationServices,
    path: str | Path | None = None,
    *,
    metric: str | None = None,
    speaker_id: str | None = None,
    filename: str | None = None,
    include_embedding: bool = False,
    text: str | None = None,
    paths: list[str] | tuple[str, ...] | None = None,
    display_name: str | None = None,
    mode: str | None = None,
    speaker_label: str | None = None,
    directory: str | None = None,
    csv_output: str | None = None,
) -> dict[str, Any]:
    """Run one analysis operation and return a JSON-safe response payload.

    Shared by the inline executor (in-process) and the subprocess worker so both
    modes produce byte-for-byte identical payloads.
    """
    if isinstance(path, str):
        path = Path(path)
    if operation == "synthesize":
        if runtime.synthesis is None:
            raise ModelUnavailableError("Speech synthesis is disabled")
        speech_result, speech_artifacts = runtime.synthesis.synthesize(text or "")
        return synthesis_payload(speech_result, speech_artifacts)
    if operation == "enroll":
        enroll_paths = [Path(item) for item in (paths or [])]
        generated = False
        effective_display: str | None
        if mode == "newPerson":
            label = (display_name or speaker_id or "").strip()
            if not label:
                raise ValueError("A display name or speaker id is required in newPerson mode")
            external_id = generate_unique_speaker_id(label, runtime.repository.has_speaker)
            effective_display = label
            generated = True
        else:
            external_id = speaker_id or ""
            effective_display = display_name
        enroll_result = runtime.enrollment.enroll(external_id, enroll_paths, effective_display)
        result_payload = (
            serialize({**asdict(enroll_result), "generatedId": True})
            if generated
            else serialize(enroll_result)
        )
        return result_payload
    if operation == "gsm_analyze":
        if directory is None:
            raise ValueError("directory is required")
        enrollment_config = runtime.config.enrollment
        if enrollment_config.gsm_use_channel_sides:
            report = analyze_gsm_folder(
                directory,
                preprocessor=runtime.enrollment.preprocessor,
                vad=runtime.enrollment.vad,
                max_correlation=enrollment_config.gsm_max_correlation,
                min_energy=enrollment_config.gsm_min_channel_energy,
            )
        else:
            report = analyze_named_gsm_folder(directory)
        if csv_output:
            csv_path = write_gsm_csv_report(report, csv_output)
        else:
            default_csv = Path(runtime.config.paths.reports) / (
                f"gsm-analysis-{datetime.now(UTC):%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:6]}.csv"
            )
            default_csv.parent.mkdir(parents=True, exist_ok=True)
            csv_path = write_gsm_csv_report(report, default_csv)
        return serialize({"csv_output": str(csv_path), **serialize_gsm_report(report)})
    if operation == "enroll_detected":
        if path is None:
            raise ValueError("An audio path is required")
        label = speaker_label or ""
        try:
            extracted = runtime.pipeline.detected_speaker_clips(path, label)
        except KeyError as exc:
            raise EnrollmentValidationError(
                f"No speaker labelled '{label}' was found in the analysis. "
                "Re-run the analysis if the result is stale."
            ) from exc
        clips = extracted["clips"]
        if not clips:
            raise EnrollmentValidationError("The selected speaker has no audio segments")
        sample_rate = extracted["sample_rate"]
        disp = (display_name or "").strip() or None
        generated = False
        sid = ""
        with tempfile.TemporaryDirectory(prefix="sesatlas-enroll-") as temporary:
            clip_paths = [Path(temporary) / "speaker.wav"]
            sf.write(
                clip_paths[0],
                np.concatenate([np.asarray(samples, dtype=np.float32) for samples in clips]),
                sample_rate,
            )
            if mode == "existing":
                sid = speaker_id or ""
                if not sid:
                    raise ValueError("speakerId is required in existing mode")
                enroll_result = runtime.enrollment.enroll(
                    sid, clip_paths, disp, apply_hard_filter=False
                )
            else:
                gen_label = disp or label
                sid = generate_unique_speaker_id(gen_label, runtime.repository.has_speaker)
                enroll_result = runtime.enrollment.enroll(
                    sid, clip_paths, gen_label, apply_hard_filter=False
                )
                generated = True
        response = serialize(asdict(enroll_result))
        response["generatedId"] = generated
        response["clipCount"] = len(clips)
        return response
    if path is None:
        raise ValueError(f"Operation {operation} requires an audio path")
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
        if hasattr(runtime.pipeline, "process_with_tracks"):
            result, tracks = runtime.pipeline.process_with_tracks(path, metric)
            emotion = (
                runtime.emotion.analyze_audio(
                    path, precomputed_tracks=tracks, sample_rate=result.sample_rate
                )
                if runtime.emotion
                else None
            )
        else:
            result = runtime.pipeline.process(path, metric)
            emotion = runtime.emotion.analyze_audio(path) if runtime.emotion else None
        # Uploads arrive as server-side temp files; report the client's
        # original filename instead of the temp name in the payload.
        if filename:
            result = replace(result, file=Path(filename).name)
            if emotion is not None:
                emotion = replace(emotion, file=Path(filename).name)
        return processing_payload(result, emotion)
    if operation == "diarize":
        return {"segments": serialize(runtime.pipeline.diarize(path))}
    if operation == "emotion":
        if runtime.emotion is None:
            raise ModelUnavailableError("Emotion analysis is disabled")
        emotion_result = runtime.emotion.analyze_audio(path)
        if filename:
            emotion_result = replace(emotion_result, file=Path(filename).name)
        return serialize(emotion_result)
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
            text=envelope.get("text"),
            paths=envelope.get("paths"),
            display_name=envelope.get("displayName"),
            mode=envelope.get("mode"),
            speaker_label=envelope.get("speakerLabel"),
            directory=envelope.get("directory"),
            csv_output=envelope.get("csvOutput"),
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
                _write_line(protocol, _serve_one(runtime, stripped))
    finally:
        runtime.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
