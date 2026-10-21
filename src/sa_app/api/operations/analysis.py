"""Analysis operations for the inference executor."""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from typing import Any
from uuid import uuid4

from sa_app.api.serializers import processing_payload, transcription_payload, synthesis_payload
from sa_app.api.serializers import serialize
from sa_core.exceptions import (
    InvalidAudioError,
    ModelUnavailableError,
    SpeakerRecognitionError,
)
from dataclasses import replace
from datetime import UTC, datetime

from sa_app.api.inference_executor import InferenceCrashError, InferenceTimeoutError


def op_identify_metrics(runtime: Any, *, path: Any = None, **kwargs: Any) -> dict[str, Any]:
    results = runtime.pipeline.identify_metrics(path, ["hybrid", "cosine", "l2", "hamming"])
    return {"results": serialize(results)}


def op_identify(runtime: Any, *, path: Any = None, metric: str | None = None, **kwargs: Any) -> dict[str, Any]:
    result = runtime.pipeline.process(path, metric)
    if len(result.speakers) != 1:
        raise InvalidAudioError(
            "Identify expects one speaker stream; use /v1/process for multi-speaker audio"
        )
    return serialize(result.speakers[0])


def op_verify(
    runtime: Any, *, path: Any = None, speaker_id: str | None = None, metric: str | None = None, **kwargs: Any
) -> dict[str, Any]:
    if not speaker_id:
        raise ValueError("speakerId is required for verification")
    return serialize(runtime.pipeline.verify(path, speaker_id, metric))


def op_process(
    runtime: Any, *, path: Any = None, metric: str | None = None, filename: str | None = None, **kwargs: Any
) -> dict[str, Any]:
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
    if filename:
        result = replace(result, file=Path(filename).name)
        if emotion is not None:
            emotion = replace(emotion, file=Path(filename).name)
    return processing_payload(result, emotion)


def op_diarize(runtime: Any, *, path: Any = None, **kwargs: Any) -> dict[str, Any]:
    return {"segments": serialize(runtime.pipeline.diarize(path))}


def op_emotion(runtime: Any, *, path: Any = None, filename: str | None = None, **kwargs: Any) -> dict[str, Any]:
    if runtime.emotion is None:
        raise ModelUnavailableError("Emotion analysis is disabled")
    emotion_result = runtime.emotion.analyze_audio(path)
    if filename:
        emotion_result = replace(emotion_result, file=Path(filename).name)
    return serialize(emotion_result)


def op_transcribe(runtime: Any, *, path: Any = None, filename: str | None = None, **kwargs: Any) -> dict[str, Any]:
    if runtime.transcription is None:
        raise ModelUnavailableError("Speech-to-text is disabled")
    stt_result, artifacts = runtime.transcription.transcribe(path, filename or "audio")
    return transcription_payload(stt_result, artifacts)


def op_embed(runtime: Any, *, path: Any = None, include_embedding: bool = False, **kwargs: Any) -> dict[str, Any]:
    vector = runtime.pipeline.embed_file(path)
    payload: dict[str, Any] = {
        "embeddingModel": runtime.embedder.model_key,
        "dimension": int(vector.size),
        "normalized": True,
    }
    if include_embedding:
        payload["embedding"] = [float(x) for x in vector.tolist()]
    return payload


OPERATIONS = {
    "identify_metrics": op_identify_metrics,
    "identify": op_identify,
    "verify": op_verify,
    "process": op_process,
    "diarize": op_diarize,
    "emotion": op_emotion,
    "transcribe": op_transcribe,
    "embed": op_embed,
}