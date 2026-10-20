from sa_core.diarization.refine import merge_adjacent_segments, prune_spurious_clusters
from sa_core.types import DiarizedSegment


def test_merge_adjacent_segments():
    segments = [
        DiarizedSegment(0.0, 1.0, "SPEAKER_00"),
        DiarizedSegment(1.0, 2.0, "SPEAKER_00"),
        DiarizedSegment(2.0, 3.0, "SPEAKER_01"),
    ]
    merged = merge_adjacent_segments(segments)
    assert len(merged) == 2
    assert merged[0].start_seconds == 0.0
    assert merged[0].end_seconds == 2.0
    assert merged[0].speaker_label == "SPEAKER_00"
    assert merged[1].speaker_label == "SPEAKER_01"


def test_prune_spurious_clusters():
    # SPEAKER_01 has only 0.2s duration while SPEAKER_00 has 3.0s
    segments = [
        DiarizedSegment(0.0, 1.5, "SPEAKER_00"),
        DiarizedSegment(1.5, 1.7, "SPEAKER_01"),  # spurious 0.2s cluster
        DiarizedSegment(1.7, 3.2, "SPEAKER_00"),
    ]
    pruned = prune_spurious_clusters(segments, min_cluster_duration_seconds=0.5)
    # Should reassign to SPEAKER_00 and merge
    assert len(pruned) == 1
    assert pruned[0].speaker_label == "SPEAKER_00"
    assert pruned[0].start_seconds == 0.0
    assert pruned[0].end_seconds == 3.2


def test_prune_spurious_clusters_preserves_valid():
    segments = [
        DiarizedSegment(0.0, 1.5, "SPEAKER_00"),
        DiarizedSegment(1.5, 2.5, "SPEAKER_01"),  # 1.0s valid
    ]
    pruned = prune_spurious_clusters(segments, min_cluster_duration_seconds=0.5)
    assert len(pruned) == 2
    assert pruned[0].speaker_label == "SPEAKER_00"
    assert pruned[1].speaker_label == "SPEAKER_01"
