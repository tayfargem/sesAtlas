"""Unit tests for duplicate detection and supervised merging (0.13.0).

Covers :func:`detect_duplicates` (real NumPy search backend + shared
``score_speaker`` scoring), duplicate/suggestion threshold semantics,
connected-component clustering, canonical-target selection, the
``SpeakerManagementConfig`` validation, cluster merging through a real
``SpeakerRepository``, and the API serializers.
"""

import numpy as np
import pytest

from sa_speaker.config import (
    SearchConfig,
    SpeakerManagementConfig,
)
from sa_speaker.enrollment.dedup import (
    DuplicateCluster,
    DuplicatePair,
    detect_duplicates,
    merge_cluster,
    serialize_duplicate_cluster,
    serialize_duplicate_pair,
)
from sa_speaker.persistence import SpeakerRepository
from sa_speaker.search.numpy_search import NumPySearchBackend
from sa_speaker.types import (
    SpeakerProfile,
    SpeakerReference,
)

MODEL_KEY = "unit_test"


def _profile(
    identity: str, embedding: np.ndarray, ref_count: int, internal_id: int
) -> SpeakerProfile:
    return SpeakerProfile(
        internal_id=internal_id,
        speaker_id=identity,
        display_name=None,
        embedding=np.asarray(embedding, dtype=np.float32),
        model_key=MODEL_KEY,
        dimension=len(embedding),
        reference_count=ref_count,
        normalized=True,
    )


def _reference(identity: str, embedding: np.ndarray, internal_id: int) -> SpeakerReference:
    return SpeakerReference(
        internal_id=internal_id,
        speaker_internal_id=internal_id,
        speaker_id=identity,
        display_name=None,
        embedding=np.asarray(embedding, dtype=np.float32),
        model_key=MODEL_KEY,
        dimension=len(embedding),
        audio_sha256=f"sha:{identity}:{internal_id}",
        source_name="tone.wav",
        recording_id=None,
        channel_index=0,
        speech_duration_seconds=5.0,
        vad_activity_ratio=1.0,
        clipping_ratio=0.0,
        quality_score=1.0,
        active=True,
    )


def _catalog(
    entries: list[tuple[str, np.ndarray, int]],
) -> tuple[list[SpeakerProfile], list[SpeakerReference]]:
    """Build profiles and references; reference embeddings equal centroids."""
    profiles: list[SpeakerProfile] = []
    references: list[SpeakerReference] = []
    for index, (identity, embedding, ref_count) in enumerate(entries):
        profiles.append(_profile(identity, embedding, ref_count, index))
        start = index * 1000
        references.extend(
            _reference(identity, embedding, start + ref_index) for ref_index in range(ref_count)
        )
    return profiles, references


def _backend(profiles, references, metric: str = "hybrid") -> NumPySearchBackend:
    search = NumPySearchBackend(MODEL_KEY, profiles[0].dimension, SearchConfig(metric=metric))
    search.rebuild(profiles, references=references)
    return search


def _default_config(**overrides) -> SpeakerManagementConfig:
    return SpeakerManagementConfig(**overrides)


def test_identical_embeddings_form_a_cluster_with_most_referenced_canonical():
    a = np.array([1.0, 0.0], dtype=np.float32)
    profiles, references = _catalog(
        [
            ("dup-a", a, 2),
            ("dup-b", a, 1),
            ("other", np.array([0.0, 1.0], dtype=np.float32), 1),
        ]
    )
    search = _backend(profiles, references)
    clusters, suggestions = detect_duplicates(profiles, references, search, _default_config())

    assert suggestions == []
    assert len(clusters) == 1
    cluster = clusters[0]
    assert cluster.members == ["dup-a", "dup-b"]
    assert cluster.canonical_id == "dup-a"  # most references
    assert cluster.reference_counts == {"dup-a": 2, "dup-b": 1}
    assert cluster.component_score >= 0.95
    assert {frozenset((p.source_id, p.target_id)) for p in cluster.scores} == {
        frozenset(("dup-a", "dup-b"))
    }


def test_sub_threshold_pair_is_a_suggestion_not_a_cluster():
    # cosine 0.70 -> hybrid in [0.80, 0.95) for any hamming component
    theta = np.arccos(0.70)
    a = np.array([1.0, 0.0], dtype=np.float32)
    b = np.array([np.cos(theta), np.sin(theta)], dtype=np.float32)
    profiles, references = _catalog(
        [
            ("near-a", a, 1),
            ("near-b", b, 3),
        ]
    )
    search = _backend(profiles, references)
    clusters, suggestions = detect_duplicates(profiles, references, search, _default_config())

    assert clusters == []
    assert len(suggestions) == 1
    suggestion = suggestions[0]
    assert {suggestion.source_id, suggestion.target_id} == {"near-a", "near-b"}
    assert _default_config().suggestion_score_threshold <= suggestion.score < 0.95
    assert suggestion.canonical_id == "near-b"  # most references


def test_transitive_chain_clusters_into_one_group():
    theta = np.arccos(0.97)
    a = np.array([1.0, 0.0], dtype=np.float32)
    b = np.array([np.cos(theta), np.sin(theta)], dtype=np.float32)
    c = np.array([np.cos(2 * theta), np.sin(2 * theta)], dtype=np.float32)
    profiles, references = _catalog(
        [
            ("chain-a", a, 1),
            ("chain-b", b, 1),
            ("chain-c", c, 1),
            ("far", np.array([-1.0, 0.0], dtype=np.float32), 1),
        ]
    )
    search = _backend(profiles, references)
    clusters, suggestions = detect_duplicates(profiles, references, search, _default_config())

    # A-B and B-C are duplicates (hybrid >= 0.95); A-C is a suggestion.
    assert {tuple(sorted(cluster.members)) for cluster in clusters} == {
        ("chain-a", "chain-b", "chain-c")
    }
    assert {frozenset((p.source_id, p.target_id)) for p in suggestions} == {
        frozenset(("chain-a", "chain-c"))
    }
    canonical = clusters[0].canonical_id
    assert canonical in {"chain-a", "chain-b", "chain-c"}
    assert canonical not in {"far"}


def test_speaker_without_references_is_skipped():
    a = np.array([1.0, 0.0], dtype=np.float32)
    profiles, references = _catalog([("has-refs", a, 1)])
    # A profile whose speaker has no reference rows must not query or appear.
    ghost = _profile("no-refs", a, 0, 99)
    profiles = profiles + [ghost]
    search = _backend(profiles, references)
    clusters, suggestions = detect_duplicates(profiles, references, search, _default_config())

    assert clusters == []
    assert suggestions == []
    assert {p.speaker_id for p in profiles} == {"has-refs", "no-refs"}


def test_scan_follows_search_metric():
    theta = np.arccos(0.70)
    a = np.array([1.0, 0.0], dtype=np.float32)
    b = np.array([np.cos(theta), np.sin(theta)], dtype=np.float32)
    profiles, references = _catalog([("x-a", a, 1), ("x-b", b, 1)])
    search = _backend(profiles, references, metric="hybrid")
    _clusters, suggestions = detect_duplicates(profiles, references, search, _default_config())
    assert suggestions, "hybrid scale should surface the pair as a suggestion"


def test_dedup_metric_override_is_ignored_with_a_warning():
    """A configured override must not score the scan on another metric's scale.

    The thresholds are single values rather than per-metric profiles, so an
    override would compare 0.95 against the wrong distribution.
    """
    theta = np.arccos(0.70)
    a = np.array([1.0, 0.0], dtype=np.float32)
    b = np.array([np.cos(theta), np.sin(theta)], dtype=np.float32)
    profiles, references = _catalog([("x-a", a, 1), ("x-b", b, 1)])
    search = _backend(profiles, references, metric="hybrid")
    with pytest.warns(UserWarning, match="dedup_metric is ignored"):
        config = _default_config(dedup_metric="cosine")
    # Same outcome as the unconfigured hybrid scan: the override changes nothing.
    clusters, suggestions = detect_duplicates(profiles, references, search, config)
    _clusters, auto_suggestions = detect_duplicates(profiles, references, search, _default_config())
    assert clusters == _clusters
    assert suggestions == auto_suggestions
    assert suggestions, "the override must not silence the hybrid-scale suggestion"


def test_empty_catalog_is_handled():
    profiles: list[SpeakerProfile] = []
    references: list[SpeakerReference] = []
    search = NumPySearchBackend(MODEL_KEY, 8, SearchConfig(metric="hybrid"))
    clusters, suggestions = detect_duplicates(profiles, references, search, _default_config())
    assert clusters == []
    assert suggestions == []


def test_config_defaults_and_validation():
    config = SpeakerManagementConfig()
    assert config.dedup_enabled is True
    assert config.duplicate_score_threshold == 0.95
    assert config.suggestion_score_threshold == 0.80
    assert config.dedup_metric == "auto"
    assert config.dedup_top_k == 20

    with pytest.raises(ValueError, match="suggestion_score_threshold"):
        SpeakerManagementConfig(duplicate_score_threshold=0.90, suggestion_score_threshold=0.95)
    with pytest.raises(ValueError):
        SpeakerManagementConfig(duplicate_score_threshold=1.5)
    with pytest.raises(ValueError):
        SpeakerManagementConfig(dedup_top_k=0)
    # Boundary values are acceptable.
    SpeakerManagementConfig(duplicate_score_threshold=1.0, suggestion_score_threshold=1.0)


def test_merge_cluster_absorbs_members_into_canonical(tmp_path):
    repository = SpeakerRepository(tmp_path / "speakers.db")
    a = np.array([1.0, 0.0], dtype=np.float32)
    b = np.array([1.0, 0.0], dtype=np.float32)
    for identity, embedding in (("keep", a), ("drop", b)):
        for index in range(2):
            repository.add_reference(
                identity,
                None,
                MODEL_KEY,
                embedding,
                audio_sha256=f"sha:{identity}-{index}",
                source_name="tone.wav",
                recording_id=None,
                channel_index=0,
                speech_duration_seconds=5.0,
                vad_activity_ratio=1.0,
                clipping_ratio=0.0,
                quality_score=1.0,
            )
        repository.select_active_references(
            identity, MODEL_KEY, limit=10, quality_weight=0.75, diversity_weight=0.25
        )

    cluster = DuplicateCluster(
        members=["drop", "keep"],
        canonical_id="keep",
        component_score=1.0,
    )
    summary = merge_cluster(repository, cluster, max_active_references=10)

    assert summary["canonicalId"] == "keep"
    assert summary["mergedIds"] == ["drop"]
    assert summary["movedReferenceCount"] == 2
    assert repository.has_speaker("keep") is True
    assert repository.has_speaker("drop") is False
    references = repository.list_references(MODEL_KEY, "keep", active_only=False)
    assert len(references) == 4
    assert {item.audio_sha256 for item in references} == {
        "sha:drop-0",
        "sha:drop-1",
        "sha:keep-0",
        "sha:keep-1",
    }


def test_serializers_shape():
    pair = DuplicatePair("a", "b", 0.87, "a")
    cluster = DuplicateCluster(
        members=["a", "b"],
        canonical_id="a",
        component_score=0.87,
        reference_counts={"a": 2, "b": 1},
        scores=[pair],
    )
    assert serialize_duplicate_pair(pair) == {
        "sourceId": "a",
        "targetId": "b",
        "score": 0.87,
        "canonicalId": "a",
    }
    payload = serialize_duplicate_cluster(cluster)
    assert payload["canonicalId"] == "a"
    assert payload["memberIds"] == ["a", "b"]
    assert payload["componentScore"] == 0.87
    assert payload["referenceCounts"] == {"a": 2, "b": 1}
    assert payload["scores"] == [{"sourceId": "a", "targetId": "b", "score": 0.87}]
