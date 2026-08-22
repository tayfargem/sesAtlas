import numpy as np
import pytest

from speaker_recognition.config.models import SearchConfig
from speaker_recognition.domain.models import (
    QueryEmbeddingSet,
    SpeakerProfile,
    SpeakerReference,
)
from speaker_recognition.matching import metric_scores, score_speaker, simhash_codes
from speaker_recognition.search.numpy_search import NumPySearchBackend


def reference(identifier, speaker_id, vector, quality=1.0):
    value = np.asarray(vector, dtype=np.float32)
    return SpeakerReference(
        identifier,
        1 if speaker_id == "A" else 2,
        speaker_id,
        None,
        value,
        "model",
        value.size,
        f"hash-{identifier}",
        f"{identifier}.wav",
        None,
        0,
        3.0,
        1.0,
        0.0,
        quality,
        True,
    )


def test_metric_formulas_have_common_higher_is_better_direction():
    config = SearchConfig(metric="hybrid")
    query = np.array([[1.0, 0.0]], dtype=np.float32)
    references = np.array([[1.0, 0.0], [0.0, 1.0]], dtype=np.float32)

    cosine, _ = metric_scores(query, references, "cosine", config)
    l2, components = metric_scores(query, references, "l2", config)
    hamming, _ = metric_scores(query, references, "hamming", config)
    hybrid, hybrid_components = metric_scores(query, references, "hybrid", config)

    np.testing.assert_allclose(cosine, [[1.0, 0.0]], atol=1e-6)
    assert l2[0, 0] == pytest.approx(1.0)
    assert l2[0, 1] == pytest.approx(1.0 - np.sqrt(2.0) / 2.0)
    assert components["l2_distance"][0, 1] == pytest.approx(np.sqrt(2.0))
    assert hamming[0, 0] == 1.0
    np.testing.assert_allclose(
        hybrid,
        0.8 * ((cosine + 1.0) / 2.0) + 0.2 * hybrid_components["hamming"],
    )


def test_simhash_is_deterministic_and_256_bits():
    vectors = np.eye(3, dtype=np.float32)
    first = simhash_codes(vectors, 256, 42)
    second = simhash_codes(vectors, 256, 42)
    assert first.shape == (3, 32)
    np.testing.assert_array_equal(first, second)


def test_speaker_rerank_uses_top_m_references_and_centroid():
    config = SearchConfig(
        metric="cosine",
        rerank_top_m=2,
        reference_evidence_weight=0.75,
        centroid_evidence_weight=0.25,
    )
    query = QueryEmbeddingSet(
        centroid=np.array([1.0, 0.0], dtype=np.float32),
        windows=np.array([[1.0, 0.0]], dtype=np.float32),
        weights=np.ones(1, dtype=np.float32),
    )
    references = [
        reference(1, "A", [1.0, 0.0]),
        reference(2, "A", [0.8, 0.6]),
        reference(3, "A", [0.0, 1.0]),
    ]

    result = score_speaker(
        query, np.array([1.0, 0.0], dtype=np.float32), references, "cosine", config
    )

    assert result.reference_evidence == pytest.approx(0.9)
    assert result.centroid_evidence == pytest.approx(1.0)
    assert result.score == pytest.approx(0.925)


@pytest.mark.parametrize("metric", ["cosine", "l2", "hamming", "hybrid"])
def test_numpy_multi_reference_search_supports_every_metric(metric):
    config = SearchConfig(
        metric=metric,
        top_k=2,
        reference_top_k=4,
        centroid_top_k=2,
        max_candidate_speakers=2,
    )
    profiles = [
        SpeakerProfile(1, "A", None, np.array([1, 0, 0, 0]), "model", 4, 2, True),
        SpeakerProfile(2, "B", None, np.array([0, 1, 0, 0]), "model", 4, 2, True),
    ]
    references = [
        reference(11, "A", [1, 0, 0, 0]),
        reference(12, "A", [0.9, 0.1, 0, 0]),
        reference(21, "B", [0, 1, 0, 0]),
        reference(22, "B", [0.1, 0.9, 0, 0]),
    ]
    backend = NumPySearchBackend("model", 4, config)
    backend.rebuild(profiles, 1, references)

    candidates = backend.search(np.array([1, 0, 0, 0]), 2, metric)

    assert candidates[0].speaker_id == "A"
    assert candidates[0].metric == metric
    assert candidates[0].reference_count == 2
    assert candidates[0].candidate_pool_size == 2
