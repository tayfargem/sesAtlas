"""Deterministic diarization post-processing shared by inference and enrollment.

``SpeakerPipeline`` and the multi-speaker enrollment path must apply the same
VAD intersection and overlap resolution so persona boundaries agree between
analysis and registration.
"""

from collections import defaultdict
from itertools import pairwise

from sa_core.types import DiarizedSegment, SpeechSegment


def intersect_diarization(
    diarized: list[DiarizedSegment], speech: list[SpeechSegment]
) -> list[DiarizedSegment]:
    """Clip diarized segments onto active-speech intervals (VAD ∩ diarization)."""
    if not diarized or not speech:
        return []
    # If both lists are sorted by start time, two-pointer sweep is O(N + M)
    sorted_diarized = sorted(diarized, key=lambda s: (s.start_seconds, s.end_seconds))
    sorted_speech = sorted(speech, key=lambda s: (s.start_seconds, s.end_seconds))
    output: list[DiarizedSegment] = []
    d_idx = 0
    s_idx = 0
    n_diar = len(sorted_diarized)
    n_speech = len(sorted_speech)

    while d_idx < n_diar and s_idx < n_speech:
        d_seg = sorted_diarized[d_idx]
        s_seg = sorted_speech[s_idx]

        start = max(d_seg.start_seconds, s_seg.start_seconds)
        end = min(d_seg.end_seconds, s_seg.end_seconds)
        if end > start:
            output.append(DiarizedSegment(start, end, d_seg.speaker_label))

        if d_seg.end_seconds < s_seg.end_seconds:
            d_idx += 1
        elif s_seg.end_seconds < d_seg.end_seconds:
            s_idx += 1
        else:
            d_idx += 1
            s_idx += 1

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
