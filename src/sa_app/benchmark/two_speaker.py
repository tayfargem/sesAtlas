"""Two-speaker evaluation metrics and test utilities."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from sa_core.types import DiarizedSegment


@dataclass
class TwoSpeakerMetrics:
    total_recordings: int = 0
    correct_speaker_count: int = 0
    speaker_count_accuracy: float = 0.0
    second_speaker_detected: int = 0
    second_speaker_expected: int = 0
    second_speaker_recall: float = 0.0
    top1_correct: int = 0
    top1_accuracy: float = 0.0
    decisions: dict[str, int] = field(default_factory=dict)
    average_latency_ms: float = 0.0
    latency_p50_ms: float = 0.0
    latency_p95_ms: float = 0.0


def evaluate_speaker_counts(
    hypotheses: list[int],
    references: list[int],
) -> tuple[int, float]:
    """Calculate accuracy of detected speaker counts."""
    if not references:
        return 0, 0.0
    correct = sum(1 for hyp, ref in zip(hypotheses, references, strict=False) if hyp == ref)
    return correct, float(correct / len(references))


def evaluate_second_speaker_recall(
    detected_speakers_per_call: list[int],
    expected_two_speaker_mask: list[bool],
) -> tuple[int, int, float]:
    """Evaluate recall of second speaker when 2 or more speakers are expected."""
    expected = sum(1 for is_two in expected_two_speaker_mask if is_two)
    if expected == 0:
        return 0, 0, 1.0
    detected = sum(
        1
        for count, is_two in zip(
            detected_speakers_per_call, expected_two_speaker_mask, strict=False
        )
        if is_two and count >= 2
    )
    return detected, expected, float(detected / expected)


def synthesize_two_speaker_mix(
    stream1: np.ndarray,
    stream2: np.ndarray,
    sample_rate: int = 16000,
    *,
    snr_db: float = 0.0,
    overlap_ratio: float = 0.2,
) -> tuple[np.ndarray, list[DiarizedSegment]]:
    """Synthesize a deterministic 2-speaker audio mixture for unit testing.

    Returns the mixed mono waveform and the ground-truth diarized segments.
    """
    len1 = len(stream1)
    len2 = len(stream2)
    if len1 == 0 or len2 == 0:
        raise ValueError("Streams must not be empty")

    shift = max(0, int(len1 * (1.0 - overlap_ratio)))
    total_len = max(len1, shift + len2)
    mix = np.zeros(total_len, dtype=np.float32)

    rms1 = float(np.sqrt(np.mean(stream1**2))) if len1 else 1.0
    rms2 = float(np.sqrt(np.mean(stream2**2))) if len2 else 1.0
    scale2 = (rms1 / max(1e-6, rms2)) * (10.0 ** (-snr_db / 20.0))

    mix[:len1] += stream1
    mix[shift : shift + len2] += stream2 * scale2

    peak = float(np.max(np.abs(mix)))
    if peak > 1.0:
        mix /= peak

    segments = [
        DiarizedSegment(0.0, float(len1 / sample_rate), "SPEAKER_00"),
        DiarizedSegment(
            float(shift / sample_rate), float((shift + len2) / sample_rate), "SPEAKER_01"
        ),
    ]
    return mix, segments
