"""Post-clustering refinement for diarization.

Refines diarized segments to merge spurious over-clustered speaker partitions
and validate speaker clusters without redundant heavy model re-runs.
"""

from __future__ import annotations

from collections import defaultdict

from sa_core.types import DiarizedSegment


def merge_adjacent_segments(segments: list[DiarizedSegment]) -> list[DiarizedSegment]:
    """Merge contiguous adjacent segments with the same speaker label."""
    if not segments:
        return []
    sorted_segs = sorted(segments, key=lambda s: (s.start_seconds, s.end_seconds))
    merged: list[DiarizedSegment] = [sorted_segs[0]]
    for curr in sorted_segs[1:]:
        prev = merged[-1]
        is_adjacent = abs(prev.end_seconds - curr.start_seconds) < 1e-4
        if prev.speaker_label == curr.speaker_label and is_adjacent:
            merged[-1] = DiarizedSegment(prev.start_seconds, curr.end_seconds, prev.speaker_label)
        else:
            merged.append(curr)
    return merged


def prune_spurious_clusters(
    segments: list[DiarizedSegment],
    *,
    min_cluster_duration_seconds: float = 0.5,
) -> list[DiarizedSegment]:
    """Filter out speaker clusters that have negligible total active speech duration.

    If a cluster speaks for less than ``min_cluster_duration_seconds`` across the entire recording,
    it is commonly an artifact or background click. Re-assigns such tiny slices to the nearest
    surrounding speaker label if available, or drops them.
    """
    if len(segments) <= 1:
        return segments

    durations: dict[str, float] = defaultdict(float)
    for seg in segments:
        durations[seg.speaker_label] += seg.duration_seconds

    # If only one speaker or all speakers exceed threshold, keep as is
    valid_speakers = {spk for spk, dur in durations.items() if dur >= min_cluster_duration_seconds}
    if not valid_speakers or len(valid_speakers) == len(durations):
        return segments

    # Dominant speaker fallback
    dominant_speaker = max(durations.keys(), key=lambda k: durations[k])
    pruned: list[DiarizedSegment] = []
    for seg in segments:
        if seg.speaker_label in valid_speakers:
            pruned.append(seg)
        else:
            # Reassign to dominant valid speaker
            target_spk = (
                dominant_speaker
                if dominant_speaker in valid_speakers
                else next(iter(valid_speakers))
            )
            pruned.append(DiarizedSegment(seg.start_seconds, seg.end_seconds, target_spk))

    return merge_adjacent_segments(pruned)
