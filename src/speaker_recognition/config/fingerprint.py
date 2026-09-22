"""Configuration fingerprinting for embedding provenance tracking."""

from __future__ import annotations

import json
from typing import Any

from speaker_recognition.config.models import ApplicationConfig


def extract_extraction_config(config: ApplicationConfig) -> dict[str, Any]:
    """Extract critical parameters that directly affect embedding output."""
    extracted: dict[str, Any] = {
        "window_seconds": config.embedding.window_seconds,
        "window_hop_seconds": config.embedding.window_hop_seconds,
        "max_query_windows": config.embedding.max_query_windows,
        "min_segment_seconds": config.embedding.min_segment_seconds,
        "target_sample_rate": config.audio.target_sample_rate,
        "channel_mode": config.audio.channel_mode,
        "vad_threshold": config.vad.threshold,
        "vad_min_speech_duration_ms": config.vad.min_speech_duration_ms,
        "vad_min_silence_duration_ms": config.vad.min_silence_duration_ms,
    }
    # Only embedding-affecting audio options; defaults (full/mean) are omitted so
    # profiles enrolled under the previous behavior do not mismatch spuriously.
    # Hard filtering is registration-side but changes which audio reaches the
    # embedder (only the tail), so it claims the window here.
    if config.enrollment.hard_filtering:
        extracted["analysis_window_origin"] = "tail"
        extracted["analysis_window_seconds"] = config.enrollment.hard_filter_tail_seconds
    elif config.audio.analysis_window_origin != "full":
        extracted["analysis_window_origin"] = config.audio.analysis_window_origin
        extracted["analysis_window_seconds"] = config.audio.analysis_window_seconds
    if config.audio.mono_merge != "mean":
        extracted["mono_merge"] = config.audio.mono_merge
        extracted["merge_window_seconds"] = config.audio.merge_window_seconds
    return extracted


def compute_fingerprint(config_dict: dict[str, Any]) -> str:
    """Compute a simple fingerprint from config dict using built-in hash."""
    serialized = json.dumps(config_dict, sort_keys=True, ensure_ascii=False)
    return format(abs(hash(serialized)), "x")[:16]


def compare_configs(
    stored: dict[str, Any] | None,
    current: dict[str, Any],
) -> tuple[bool, list[str]]:
    """Compare stored config with current. Returns (match, list of mismatched param names)."""
    if stored is None:
        return True, []
    mismatched = []
    for key, current_value in current.items():
        stored_value = stored.get(key)
        if stored_value != current_value:
            mismatched.append(key)
    return len(mismatched) == 0, mismatched
