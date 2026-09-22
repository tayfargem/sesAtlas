"""Deterministic diarization post-processing shared by inference and enrollment.

``SpeakerPipeline`` and the multi-speaker enrollment path must apply the same
VAD intersection and overlap resolution so persona boundaries agree between
analysis and registration.
"""

from collections import defaultdict
from itertools import pairwise

from speaker_recognition.domain.models import DiarizedSegment, SpeechSegment


def intersect_diarization(
    diarized: list[DiarizedSegment], speech: list[SpeechSegment]
) -> list[DiarizedSegment]:
    """Clip diarized segments onto active-speech intervals (VAD ∩ diarization)."""
    output: list[DiarizedSegment] = []
    for item in diarized:
        for active in speech:
            start = max(item.start_seconds, active.start_seconds)
            end = min(item.end_seconds, active.end_seconds)
            if end > start:
                output.append(DiarizedSegment(start, end, item.speaker_label))
    return output


def resolve_overlaps(segments: list[DiarizedSegment]) -> list[DiarizedSegment]:
    """Resolve overlap deterministically using total surrounding duration then label."""
    if len(segments) < 2:
        return segments
    totals: dict[str, float] = defaultdict(float)
    for item in segments:
        totals[item.speaker_label] += item.duration_seconds
    boundaries = sorted(
        {value for item in segments for value in (item.start_seconds, item.end_seconds)}
    )
    atomic: list[DiarizedSegment] = []
    for start, end in pairwise(boundaries):
        active = [
            item.speaker_label
            for item in segments
            if item.start_seconds < end and item.end_seconds > start
        ]
        if active:
            label = sorted(set(active), key=lambda value: (-totals[value], value))[0]
            if atomic and atomic[-1].speaker_label == label and atomic[-1].end_seconds == start:
                previous = atomic.pop()
                atomic.append(DiarizedSegment(previous.start_seconds, end, label))
            else:
                atomic.append(DiarizedSegment(start, end, label))
    return atomic
