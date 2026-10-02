"""Waveform slicing shared by every engine that cuts samples by time bounds."""

import numpy as np

from sa_core.types import AudioStream


def slice_samples(stream: AudioStream, start_seconds: float, end_seconds: float) -> np.ndarray:
    """Return the samples between two time bounds, clamped to the stream."""
    start = max(0, round(start_seconds * stream.sample_rate))
    end = min(stream.samples.size, round(end_seconds * stream.sample_rate))
    return stream.samples[start:end]
