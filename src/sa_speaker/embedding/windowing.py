from collections.abc import Sequence

import numpy as np

from sa_core.types import (
    AudioStream,
    SpeechSegment,
)
from sa_speaker.embedding.base import SpeakerEmbedder
from sa_speaker.types import QueryEmbeddingSet


def _slice(stream: AudioStream, start_seconds: float, end_seconds: float) -> np.ndarray:
    start = max(0, round(start_seconds * stream.sample_rate))
    end = min(stream.samples.size, round(end_seconds * stream.sample_rate))
    return stream.samples[start:end]


def embedding_windows(
    stream: AudioStream,
    segments: Sequence[SpeechSegment],
    embedder: SpeakerEmbedder,
    *,
    window_seconds: float,
    hop_seconds: float,
    max_windows: int,
    min_segment_seconds: float,
) -> QueryEmbeddingSet:
    windows: list[np.ndarray] = []
    durations: list[float] = []
    for segment in segments:
        if segment.duration_seconds < min_segment_seconds:
            continue
        if segment.duration_seconds <= window_seconds:
            waveform = _slice(stream, segment.start_seconds, segment.end_seconds)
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
            waveform = _slice(stream, float(start), float(start + window_seconds))
            if waveform.size:
                windows.append(waveform)
                durations.append(window_seconds)
    if not windows:
        raise ValueError("No speech window met the embedding duration requirement")
    if len(windows) > max_windows:
        selected = np.linspace(0, len(windows) - 1, max_windows, dtype=int)
        windows = [windows[int(index)] for index in selected]
        durations = [durations[int(index)] for index in selected]
    if hasattr(embedder, "embed_batch"):
        matrix = np.asarray(embedder.embed_batch(windows, stream.sample_rate), dtype=np.float32)
    else:
        matrix = np.stack([embedder.embed(item, stream.sample_rate) for item in windows])
    if matrix.ndim != 2 or matrix.shape[0] != len(windows):
        matrix = np.stack([embedder.embed(item, stream.sample_rate) for item in windows])
    # Imported lazily: ``enrollment.service`` imports this module, so a
    # top-level import here would create a circular import at package load.
    from sa_speaker.enrollment.centroids import aggregate_embeddings

    centroid = aggregate_embeddings(list(matrix), durations)
    return QueryEmbeddingSet(
        centroid=centroid,
        windows=matrix,
        weights=np.asarray(durations, dtype=np.float32),
    )
