from collections.abc import Sequence

import numpy as np

from sa_core.audio import slice_samples
from sa_core.types import (
    AudioStream,
    SpeechSegment,
)
from sa_speaker.embedding.base import SpeakerEmbedder
from sa_speaker.types import QueryEmbeddingSet


def extract_windows(
    stream: AudioStream,
    segments: Sequence[SpeechSegment],
    *,
    window_seconds: float,
    hop_seconds: float,
    max_windows: int,
    min_segment_seconds: float,
) -> tuple[list[np.ndarray], list[float]]:
    windows: list[np.ndarray] = []
    durations: list[float] = []
    for segment in segments:
        if segment.duration_seconds < min_segment_seconds:
            continue
        if segment.duration_seconds <= window_seconds:
            waveform = slice_samples(stream, segment.start_seconds, segment.end_seconds)
            if waveform.size:
                windows.append(waveform)
                durations.append(segment.duration_seconds)
            continue
        starts: list[float] = [
            float(value)
            for value in np.arange(
                segment.start_seconds,
                segment.end_seconds - window_seconds + 1e-9,
                hop_seconds,
            )
        ]
        final_start = segment.end_seconds - window_seconds
        if not starts or final_start - starts[-1] > 1e-6:
            starts.append(final_start)
        for start in starts:
            waveform = slice_samples(stream, float(start), float(start + window_seconds))
            if waveform.size:
                windows.append(waveform)
                durations.append(window_seconds)
    if not windows:
        # Fallback for speakers with short turns: stitch valid short segments (>= 0.25s) together
        short_segments = [s for s in segments if s.duration_seconds >= 0.25]
        if short_segments:
            stitched_chunks = [
                slice_samples(stream, s.start_seconds, s.end_seconds) for s in short_segments
            ]
            combined = np.concatenate(stitched_chunks)
            if combined.size >= int(stream.sample_rate * 0.5):  # At least 0.5s of combined speech
                if combined.size > int(stream.sample_rate * window_seconds):
                    combined = combined[: int(stream.sample_rate * window_seconds)]
                windows.append(combined)
                durations.append(float(combined.size) / stream.sample_rate)

    if not windows:
        raise ValueError("No speech window met the embedding duration requirement")
    if len(windows) > max_windows:
        selected = np.linspace(0, len(windows) - 1, max_windows, dtype=int)
        windows = [windows[int(index)] for index in selected]
        durations = [durations[int(index)] for index in selected]
    return windows, durations


def aggregate_query_windows(
    windows: list[np.ndarray],
    durations: list[float],
    matrix: np.ndarray,
    segment_aggregation: str = "duration_weighted_centroid",
) -> QueryEmbeddingSet:
    # Imported lazily: ``enrollment.service`` imports this module, so a
    # top-level import here would create a circular import at package load.
    from sa_speaker.enrollment.centroids import aggregate_embeddings

    centroid = aggregate_embeddings(list(matrix), durations)
    weights = (
        np.ones(matrix.shape[0], dtype=np.float32)
        if segment_aggregation == "centroid"
        else np.asarray(durations, dtype=np.float32)
    )
    return QueryEmbeddingSet(
        centroid=centroid,
        windows=matrix,
        weights=weights,
    )


def embedding_windows(
    stream: AudioStream,
    segments: Sequence[SpeechSegment],
    embedder: SpeakerEmbedder,
    *,
    window_seconds: float,
    hop_seconds: float,
    max_windows: int,
    min_segment_seconds: float,
    segment_aggregation: str = "duration_weighted_centroid",
) -> QueryEmbeddingSet:
    windows, durations = extract_windows(
        stream,
        segments,
        window_seconds=window_seconds,
        hop_seconds=hop_seconds,
        max_windows=max_windows,
        min_segment_seconds=min_segment_seconds,
    )
    if hasattr(embedder, "embed_batch"):
        matrix = np.asarray(embedder.embed_batch(windows, stream.sample_rate), dtype=np.float32)
    else:
        matrix = np.stack([embedder.embed(item, stream.sample_rate) for item in windows])
    if matrix.ndim != 2 or matrix.shape[0] != len(windows):
        matrix = np.stack([embedder.embed(item, stream.sample_rate) for item in windows])
    return aggregate_query_windows(
        windows, durations, matrix, segment_aggregation=segment_aggregation
    )
