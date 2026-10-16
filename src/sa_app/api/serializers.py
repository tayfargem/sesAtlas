"""Unified serialization helpers for API responses."""

from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any

from pydantic import BaseModel


def to_camel(value: str) -> str:
    first, *rest = value.split("_")
    return first + "".join(item.capitalize() for item in rest)


def serialize(value: Any) -> Any:
    """Recursively camelCase dataclass/dict/list; handles Pydantic and Path."""
    if isinstance(value, BaseModel):
        return serialize(value.model_dump(mode="json"))
    if isinstance(value, Path):
        return value.as_posix()
    if is_dataclass(value) and not isinstance(value, type):
        value = asdict(value)
    if isinstance(value, dict):
        return {to_camel(str(key)): serialize(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [serialize(item) for item in value]
    return value


def serialize_reference(reference: Any) -> dict[str, Any]:
    return {
        "id": reference.internal_id,
        "speakerId": reference.speaker_id,
        "displayName": reference.display_name,
        "modelKey": reference.model_key,
        "sourceName": reference.source_name,
        "recordingId": reference.recording_id,
        "channelIndex": reference.channel_index,
        "speechDurationSeconds": reference.speech_duration_seconds,
        "qualityScore": reference.quality_score,
        "vadActivityRatio": reference.vad_activity_ratio,
        "snrDb": reference.snr_db,
        "clippingRatio": reference.clipping_ratio,
        "active": reference.active,
        # Where the audio came from. Null for a reference enrolled outside a
        # registered source (a CLI run, an upload), which the detail page says
        # rather than rendering an empty path.
        "sourceRelativePath": reference.source_relative_path,
        "dataSourceId": reference.data_source_id,
        "dataSourceName": reference.data_source_name,
        # Speech ranges ([start, end] second pairs) the reference covers, in the
        # original file's timeline (head-crop offsets folded in); playback seeks
        # the original file to these. Null for references enrolled before the
        # column existed.
        "speechSegments": reference.speech_segments,
        "createdAt": reference.created_at,
        "updatedAt": reference.updated_at,
    }


def processing_payload(result: Any, emotion: Any | None = None) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "file": result.file,
        "processing": {
            "sampleRate": result.sample_rate,
            "channelMode": result.channel_mode,
            "vadEnabled": result.vad_enabled,
            "diarizationEnabled": result.diarization_enabled,
            "embeddingModel": result.embedding_model,
            "searchBackend": result.search_backend,
        },
        "speakers": serialize(result.speakers),
        "timing": serialize(result.timing),
        "warnings": list(getattr(result, "warnings", [])),
    }
    if emotion is not None:
        payload["emotion"] = serialize(emotion)
    return payload


def transcription_payload(result: Any, artifacts: dict[str, str]) -> dict[str, Any]:
    return {"transcript": serialize(result), "artifacts": artifacts}


def synthesis_payload(result: Any, artifacts: dict[str, str]) -> dict[str, Any]:
    return {"synthesis": serialize(result), "artifacts": artifacts}
