"""Duplicate-speaker detection and supervised merging for the catalog.

The dedup matcher reuses the configured search backend and the shared
:func:`score_speaker` scoring (via :meth:`SpeakerSearchBackend.search`) to
build a sparse pairwise similarity graph between active speakers of the
current embedding model. Pairs at or above the *duplicate* threshold are
connected into clusters (connected components) that can be auto-merged into
one canonical speaker; pairs between the *suggestion* and *duplicate*
thresholds are reported per pair so an operator can merge them manually.
"""

from collections.abc import Sequence
from contextlib import suppress
from dataclasses import dataclass, field

from sa_core.exceptions import SpeakerNotFoundError
from sa_speaker.config import SpeakerManagementConfig
from sa_speaker.matching import query_from_vector
from sa_speaker.persistence.speaker_repository import SpeakerRepository
from sa_speaker.search.base import SpeakerSearchBackend
from sa_speaker.types import (
    SpeakerProfile,
    SpeakerReference,
)


@dataclass(slots=True)
class DuplicatePair:
    """An undirected, symmetrized similarity edge between two speakers."""

    source_id: str
    target_id: str
    score: float
    canonical_id: str


@dataclass(slots=True)
class DuplicateCluster:
    """Connected component of near-identical speakers (every edge valid)."""

    members: list[str]
    canonical_id: str
    component_score: float
    reference_counts: dict[str, int] = field(default_factory=dict)
    scores: list[DuplicatePair] = field(default_factory=list)


class _UnionFind:
    def __init__(self) -> None:
        self._parent: dict[str, str] = {}

    def find(self, item: str) -> str:
        self._parent.setdefault(item, item)
        root = item
        while self._parent[root] != root:
            root = self._parent[root]
        while self._parent[item] != item:
            self._parent[item], item = root, self._parent[item]
        return root

    def union(self, first: str, second: str) -> None:
        root_a, root_b = self.find(first), self.find(second)
        if root_a != root_b:
            self._parent[root_b] = root_a


def detect_duplicates(
    profiles: Sequence[SpeakerProfile],
    references: Sequence[SpeakerReference],
    search: SpeakerSearchBackend,
    config: SpeakerManagementConfig,
) -> tuple[list[DuplicateCluster], list[DuplicatePair]]:
    """Return (auto-merge clusters, manual-merge suggestions).

    Every active speaker with a profile and at least one reference is used as
    a query against the search backend; directional scores are symmetrized
    with ``max``. Clusters are connected components of pairs scoring at or
    above ``config.duplicate_score_threshold``; suggestions are pairs between
    ``config.suggestion_score_threshold`` and the duplicate threshold.

    The scan always scores with the backend's own ``search.metric``: the two
    thresholds are single values rather than per-metric profiles, so another
    metric's score scale would compare them against the wrong distribution.
    """
    reference_counts = {profile.speaker_id: int(profile.reference_count) for profile in profiles}
    refs_by_speaker: dict[str, list[SpeakerReference]] = {}
    for reference in references:
        refs_by_speaker.setdefault(reference.speaker_id, []).append(reference)
    for profile in profiles:
        actual = len(refs_by_speaker.get(profile.speaker_id, []))
        if actual > reference_counts.get(profile.speaker_id, 0):
            reference_counts[profile.speaker_id] = actual

    selected_metric = search.config.metric
    edges: dict[tuple[str, str], float] = {}
    for profile in profiles:
        if not refs_by_speaker.get(profile.speaker_id):
            continue
        query = query_from_vector(profile.embedding)
        candidates = search.search(query, config.dedup_top_k, selected_metric)
        for candidate in candidates:
            if candidate.speaker_id == profile.speaker_id:
                continue
            first, second = sorted((profile.speaker_id, candidate.speaker_id))
            key = (first, second)
            if candidate.score > edges.get(key, -1.0):
                edges[key] = candidate.score

    suggestions = [
        DuplicatePair(
            source_id=first,
            target_id=second,
            score=score,
            canonical_id=first
            if reference_counts.get(first, 0) >= reference_counts.get(second, 0)
            else second,
        )
        for (first, second), score in edges.items()
        if config.suggestion_score_threshold <= score < config.duplicate_score_threshold
    ]

    union_find = _UnionFind()
    for (first, second), score in edges.items():
        if score >= config.duplicate_score_threshold:
            union_find.union(first, second)
    groups: dict[str, list[str]] = {}
    for profile in profiles:
        groups.setdefault(union_find.find(profile.speaker_id), []).append(profile.speaker_id)
    clusters: list[DuplicateCluster] = []
    for members in groups.values():
        if len(members) < 2:
            continue
        members_sorted = sorted(
            members,
            key=lambda speaker_id: (
                -reference_counts.get(speaker_id, 0),
                speaker_id,
            ),
        )
        pair_scores = [
            DuplicatePair(
                source_id=first,
                target_id=second,
                score=edges[(first, second)],
                canonical_id=members_sorted[0],
            )
            for first, second in sorted(
                (a, b) for a in members_sorted for b in members_sorted if a < b and (a, b) in edges
            )
        ]
        clusters.append(
            DuplicateCluster(
                members=members_sorted,
                canonical_id=members_sorted[0],
                component_score=min((item.score for item in pair_scores), default=0.0),
                reference_counts={
                    speaker_id: reference_counts.get(speaker_id, 0) for speaker_id in members_sorted
                },
                scores=pair_scores,
            )
        )
    clusters.sort(
        key=lambda cluster: (
            -len(cluster.members),
            cluster.component_score,
            cluster.canonical_id,
        )
    )
    suggestions.sort(key=lambda pair: (-pair.score, pair.source_id, pair.target_id))
    return clusters, suggestions


def merge_cluster(
    repository: SpeakerRepository,
    cluster: DuplicateCluster,
    *,
    max_active_references: int = 32,
    quality_weight: float = 0.75,
    diversity_weight: float = 0.25,
) -> dict:
    """Absorb every member of ``cluster`` into its canonical speaker.

    Mirrors the manual merge flow: each member's references are moved to the
    canonical id (identical-audio duplicates dropped), the affected models'
    active reference sets are re-selected and centroids recomputed, and the
    member ids are removed from the catalog. The caller rebuilds the search
    index once after processing all clusters.
    """
    canonical_id = cluster.canonical_id
    merged_ids = [member for member in cluster.members if member != canonical_id]
    moved = 0
    dropped = 0
    for member in merged_ids:
        summary = repository.merge_speakers(member, canonical_id)
        moved += int(summary["moved_reference_count"])
        dropped += int(summary["dropped_duplicate_count"])
        for model_key in summary["model_keys"]:
            with suppress(SpeakerNotFoundError):
                repository.select_active_references(
                    canonical_id,
                    model_key,
                    limit=max_active_references,
                    quality_weight=quality_weight,
                    diversity_weight=diversity_weight,
                )
    return {
        "canonicalId": canonical_id,
        "mergedIds": merged_ids,
        "movedReferenceCount": moved,
        "droppedDuplicateCount": dropped,
    }


def serialize_duplicate_cluster(cluster: DuplicateCluster) -> dict:
    """Presentation shape for a duplicate cluster."""
    return {
        "canonicalId": cluster.canonical_id,
        "memberIds": list(cluster.members),
        "componentScore": cluster.component_score,
        "referenceCounts": dict(cluster.reference_counts),
        "scores": [
            {
                "sourceId": pair.source_id,
                "targetId": pair.target_id,
                "score": pair.score,
            }
            for pair in cluster.scores
        ],
    }


def serialize_duplicate_pair(pair: DuplicatePair) -> dict:
    """Presentation shape for a manual-merge suggestion."""
    return {
        "sourceId": pair.source_id,
        "targetId": pair.target_id,
        "score": pair.score,
        "canonicalId": pair.canonical_id,
    }
