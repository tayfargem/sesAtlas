import numpy as np
import pytest

from sa_speaker.config import SearchConfig
from sa_speaker.matching import (
    calibrate_score,
    hybrid_retrieval_score,
    metric_scores,
    score_speaker,
    simhash_codes,
)
from sa_speaker.search.numpy_search import NumPySearchBackend
from sa_speaker.types import (
    QueryEmbeddingSet,
    SpeakerProfile,
    SpeakerReference,
)


def reference(identifier, speaker_id, vector, quality=1.0, duration=3.0, clipping=0.0):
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
        duration,
        1.0,
        clipping,
        quality,
        True,
    )


def test_hybrid_retrieval_score_returns_zero_when_no_evidence():
    assert hybrid_retrieval_score(None, None, 0.8, 0.2) == 0.0


def test_hybrid_retrieval_score_uses_available_mean_as_fallback():
    assert hybrid_retrieval_score(1.0, None, 0.8, 0.2) == pytest.approx(1.0)
    assert hybrid_retrieval_score(None, 0.5, 0.8, 0.2) == pytest.approx(0.5)


def test_score_speaker_components_match_primary_metric():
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
    ]
    result = score_speaker(
        query, np.array([1.0, 0.0], dtype=np.float32), references, "cosine", config
    )
    assert result.components["cosine"] == pytest.approx(result.score)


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


@pytest.mark.parametrize("metric", ["cosine", "hamming", "hybrid"])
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


def test_search_rerank_is_atomic_with_a_concurrent_rebuild(monkeypatch):
    """A rebuild landing mid-rerank must not drop an enrolled speaker.

    The rerank loop used to read the profile/reference maps after the
    candidate-selection lock was released; a concurrent rebuild (an enrollment
    write) could swap the maps underneath it, so a speaker whose references
    were momentarily empty vanished from the results. The paused scorer below
    reproduces that interleaving deterministically.
    """
    import threading

    import sa_speaker.search.base as base_module

    config = SearchConfig(metric="cosine", top_k=2, rerank_top_m=2, max_candidate_speakers=10)
    backend = NumPySearchBackend("model", 2, config)
    profiles = [
        SpeakerProfile(1, "A", None, np.array([1, 0], dtype=np.float32), "model", 2, 2, True),
        SpeakerProfile(2, "B", None, np.array([0, 1], dtype=np.float32), "model", 2, 2, True),
    ]
    references = [
        reference(11, "A", [1.0, 0.0]),
        reference(21, "B", [0.0, 1.0]),
    ]
    backend.rebuild(profiles, 1, references)

    entered_rerank = threading.Event()
    release_rerank = threading.Event()
    rebuild_started = threading.Event()
    real_score_speaker = base_module.score_speaker

    def pausing_score(*args, **kwargs):
        entered_rerank.set()
        release_rerank.wait(timeout=10)
        return real_score_speaker(*args, **kwargs)

    monkeypatch.setattr(base_module, "score_speaker", pausing_score)

    outcome: dict[str, list] = {}
    searcher = threading.Thread(
        target=lambda: outcome.__setitem__(
            "candidates", backend.search(np.array([1, 0], dtype=np.float32), 5)
        )
    )
    searcher.start()
    assert entered_rerank.wait(timeout=10)

    def run_rebuild() -> None:
        rebuild_started.set()
        backend.rebuild([], 2, [])

    rebuilder = threading.Thread(target=run_rebuild)
    rebuilder.start()
    assert rebuild_started.wait(timeout=10)
    release_rerank.set()
    searcher.join(timeout=10)
    rebuilder.join(timeout=10)

    assert {item.speaker_id for item in outcome["candidates"]} == {"A", "B"}


def test_hybrid_candidate_uses_combined_score():
    config = SearchConfig(
        metric="hybrid",
        top_k=2,
        reference_top_k=10,
        centroid_top_k=10,
        max_candidate_speakers=10,
    )
    profiles = [
        SpeakerProfile(1, "A", None, np.array([1, 0], dtype=np.float32), "model", 2, 1, True),
        SpeakerProfile(2, "B", None, np.array([0, 1], dtype=np.float32), "model", 2, 1, True),
    ]
    references = [
        reference(11, "A", [1, 0]),
        reference(21, "B", [0, 1]),
    ]
    backend = NumPySearchBackend("model", 2, config)
    backend.rebuild(profiles, 1, references)
    candidates = backend.search(np.array([1, 0], dtype=np.float32), 2)
    assert candidates[0].speaker_id == "A"
    assert candidates[0].score > candidates[1].score


def test_weighted_mean_reduces_outlier_sensitivity():
    config = SearchConfig(
        metric="cosine",
        top_k=2,
        reference_top_k=10,
        centroid_top_k=10,
        max_candidate_speakers=10,
    )
    profiles = [
        SpeakerProfile(1, "A", None, np.array([1, 0], dtype=np.float32), "model", 2, 2, True),
        SpeakerProfile(2, "B", None, np.array([0, 1], dtype=np.float32), "model", 2, 2, True),
    ]
    references_a = [
        reference(11, "A", [1, 0]),
        reference(12, "A", [0.9, 0.44]),
    ]
    references_b = [
        reference(21, "B", [0, 1]),
        reference(22, "B", [0.44, 0.9]),
    ]
    backend = NumPySearchBackend("model", 2, config)
    backend.rebuild(profiles, 1, references_a + references_b)
    query = QueryEmbeddingSet(
        centroid=np.array([1.0, 0.0], dtype=np.float32),
        windows=np.array([[1.0, 0.0], [0.0, 1.0]], dtype=np.float32),
        weights=np.array([0.9, 0.1], dtype=np.float32),
    )
    candidates = backend.search(query, 2)
    assert candidates[0].speaker_id == "A"


def test_reference_quality_weighting_prefers_high_quality():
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
    refs_mixed = [
        reference(1, "A", [1.0, 0.0], quality=1.0, duration=20.0),
        reference(2, "A", [0.5, 0.87], quality=0.01, duration=1.0),
    ]
    refs_equal = [
        reference(3, "A", [1.0, 0.0], quality=0.5, duration=5.0),
        reference(4, "A", [0.5, 0.87], quality=0.5, duration=5.0),
    ]
    result_mixed = score_speaker(
        query, np.array([1.0, 0.0], dtype=np.float32), refs_mixed, "cosine", config
    )
    result_equal = score_speaker(
        query, np.array([1.0, 0.0], dtype=np.float32), refs_equal, "cosine", config
    )
    assert result_mixed.reference_evidence > result_equal.reference_evidence


def test_score_calibration_disabled_by_default():
    config = SearchConfig()
    assert config.score_calibration.enabled is False


def test_score_calibration_applies_sigmoid():
    from sa_speaker.config import ScoreCalibrationConfig

    config_disabled = ScoreCalibrationConfig(enabled=False)
    config_enabled = ScoreCalibrationConfig(enabled=True, sigmoid_a=6.0, sigmoid_b=-3.0)
    raw = 0.7
    assert calibrate_score(raw, config_disabled) == pytest.approx(raw)
    calibrated = calibrate_score(raw, config_enabled)
    assert 0.0 < calibrated < 1.0
    assert calibrated == pytest.approx(1.0 / (1.0 + np.exp(-(6.0 * 0.7 - 3.0))))


@pytest.mark.parametrize("transform", ["linear", "exponential", "squared"])
def test_l2_transform_variants(transform):
    class DummyConfig:
        simhash_bits = 256
        simhash_seed = 1701
        l2_transform = transform

    query = np.array([[1.0, 0.0]], dtype=np.float32)
    refs = np.array([[1.0, 0.0], [0.0, 1.0]], dtype=np.float32)
    scores, components = metric_scores(query, refs, "l2", DummyConfig())  # type: ignore[arg-type]
    assert scores[0, 0] == pytest.approx(1.0)
    assert scores[0, 1] > 0.0
    assert scores[0, 1] < 1.0
    assert "l2_distance" in components
    assert "l2" in components


def test_search_config_l2_transform_reaches_the_l2_scorer():
    """The declared `search.l2_transform` must reach the L2 scorer, not be read
    through a getattr default that always fell back to linear."""
    query = np.array([[1.0, 0.0]], dtype=np.float32)
    refs = np.array([[1.0, 0.0], [0.0, 1.0]], dtype=np.float32)
    score, _ = metric_scores(query, refs, "l2", SearchConfig(l2_transform="exponential"))
    linear, _ = metric_scores(query, refs, "l2", SearchConfig(l2_transform="linear"))
    assert score[0, 0] == pytest.approx(1.0)
    assert score[0, 1] < linear[0, 1]


def test_l2_exponential_provides_stronger_separation():
    class LinearConfig:
        simhash_bits = 256
        simhash_seed = 1701
        l2_transform = "linear"

    class ExpConfig:
        simhash_bits = 256
        simhash_seed = 1701
        l2_transform = "exponential"

    query = np.array([[1.0, 0.0]], dtype=np.float32)
    refs = np.array([[0.0, 1.0]], dtype=np.float32)
    score_linear, _ = metric_scores(query, refs, "l2", LinearConfig())  # type: ignore[arg-type]
    score_exp, _ = metric_scores(query, refs, "l2", ExpConfig())  # type: ignore[arg-type]
    assert float(score_exp[0, 0]) < float(score_linear[0, 0])


def test_simhash_coder_instances_return_identical_results():
    from sa_speaker.matching import SimhashCoder

    vectors = np.random.default_rng(42).standard_normal((5, 128)).astype(np.float32)
    first = SimhashCoder(256, 1701).codes(vectors)
    second = SimhashCoder(256, 1701).codes(vectors)
    assert first.shape == (5, 32)
    np.testing.assert_array_equal(first, second)


def test_simhash_coder_reuses_cached_codes():
    from sa_speaker.matching import SimhashCoder

    coder = SimhashCoder(256, 1701)
    vectors = np.random.default_rng(3).standard_normal((4, 64)).astype(np.float32)

    assert coder.codes(vectors) is coder.codes(vectors)


def test_simhash_coder_is_thread_safe():
    from concurrent.futures import ThreadPoolExecutor

    from sa_speaker.matching import SimhashCoder

    coder = SimhashCoder(256, 1701)
    vectors = np.random.default_rng(7).standard_normal((4, 64)).astype(np.float32)
    expected = coder.codes(vectors)
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda _: coder.codes(vectors), range(32)))
    for result in results:
        np.testing.assert_array_equal(result, expected)


def test_hamming_metric_does_not_compute_cosine():
    config = SearchConfig(metric="hamming")
    query = np.array([[1.0, 0.0]], dtype=np.float32)
    refs = np.array([[1.0, 0.0], [0.0, 1.0]], dtype=np.float32)
    scores, components = metric_scores(query, refs, "hamming", config)
    assert "cosine" not in components
    assert "hamming" in components
    assert scores[0, 0] == pytest.approx(1.0)


def _scoring_reference(identifier, speaker_id, vector):
    value = np.asarray(vector, dtype=np.float32)
    return SpeakerReference(
        identifier,
        1,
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
        1.0,
        True,
    )


def _expanded_query():
    return QueryEmbeddingSet(
        centroid=np.array([1.0, 0.0], dtype=np.float32),
        windows=np.array([[1.0, 0.0], [0.9, 0.44], [-0.9, 0.44]], dtype=np.float32),
        weights=np.ones(3, dtype=np.float32),
    )


def test_score_speaker_centroid_evidence_uses_best_sub_center():
    config = SearchConfig(
        metric="cosine",
        rerank_top_m=2,
        reference_evidence_weight=0.5,
        centroid_evidence_weight=0.5,
    )
    query = _expanded_query()
    references = [_scoring_reference(1, "A", [1.0, 0.0])]
    profile_centroid = np.array([1.0, 0.0], dtype=np.float32)
    sub_angle = 0.4
    sub_centers = [np.array([np.cos(sub_angle), np.sin(sub_angle)], dtype=np.float32)]
    result = score_speaker(
        query, profile_centroid, references, "cosine", config, sub_centers=sub_centers
    )
    no_sub = score_speaker(query, profile_centroid, references, "cosine", config)
    assert result.centroid_evidence == pytest.approx(np.cos(sub_angle))
    assert no_sub.centroid_evidence == pytest.approx(1.0)
    assert result.centroid_evidence < no_sub.centroid_evidence


def test_numpy_centroid_term_prefers_sub_center_over_profile_centroid():
    config = SearchConfig(
        metric="cosine",
        top_k=2,
        reference_top_k=10,
        centroid_top_k=10,
        max_candidate_speakers=10,
    )
    profiles = [
        SpeakerProfile(1, "A", None, np.array([1, 0], dtype=np.float32), "model", 2, 2, True),
        SpeakerProfile(2, "B", None, np.array([0, 1], dtype=np.float32), "model", 2, 2, True),
    ]
    profiles[0].sub_centers = [np.array([np.cos(0.4), np.sin(0.4)], dtype=np.float32)]
    references = [_scoring_reference(11, "A", [1, 0]), _scoring_reference(21, "B", [0, 1])]
    backend = NumPySearchBackend("model", 2, config)
    backend.rebuild(profiles, 1, references)

    query = QueryEmbeddingSet(
        centroid=np.array([np.cos(0.4), np.sin(0.4)], dtype=np.float32),
        windows=np.array([[np.cos(0.4), np.sin(0.4)]], dtype=np.float32),
        weights=np.ones(1, dtype=np.float32),
    )
    candidates = backend.search(query, 2)
    assert candidates[0].speaker_id == "A"


def test_numpy_sub_center_indices_do_not_change_profile_candidate_pool():
    config = SearchConfig(
        metric="cosine",
        top_k=2,
        reference_top_k=10,
        centroid_top_k=10,
        max_candidate_speakers=10,
    )
    profiles = [
        SpeakerProfile(1, "A", None, np.array([1, 0], dtype=np.float32), "model", 2, 2, True),
        SpeakerProfile(2, "B", None, np.array([0, 1], dtype=np.float32), "model", 2, 2, True),
    ]
    profiles[0].sub_centers = [np.array([np.cos(0.4), np.sin(0.4)], dtype=np.float32)]
    references = [_scoring_reference(11, "A", [1, 0]), _scoring_reference(21, "B", [0, 1])]
    backend = NumPySearchBackend("model", 2, config)
    backend.rebuild(profiles, 1, references)
    assert backend._sub_center_matrix.shape == (1, 2)
    assert backend._sub_center_speakers == ["A"]


@pytest.mark.parametrize("metric", ["cosine", "l2", "hamming", "hybrid"])
def test_metric_scores_are_symmetric(metric):
    config = SearchConfig()
    rng = np.random.default_rng(123)
    q = rng.standard_normal((1, 32), dtype=np.float32)
    r = rng.standard_normal((1, 32), dtype=np.float32)

    s1, _ = metric_scores(q, r, metric, config)
    s2, _ = metric_scores(r, q, metric, config)

    np.testing.assert_allclose(s1, s2, atol=1e-6)


def test_metric_scores_raises_for_unsupported_metric():
    config = SearchConfig()
    q = np.array([[1.0, 0.0]], dtype=np.float32)
    r = np.array([[1.0, 0.0]], dtype=np.float32)

    with pytest.raises(ValueError, match="Unsupported metric"):
        metric_scores(q, r, "unknown_metric", config)


def test_score_speaker_zero_quality_weights_fall_back_to_unweighted():
    config = SearchConfig(
        metric="cosine",
        rerank_top_m=2,
        reference_evidence_weight=1.0,
        centroid_evidence_weight=0.0,
    )
    query = QueryEmbeddingSet(
        centroid=np.array([1.0, 0.0], dtype=np.float32),
        windows=np.array([[1.0, 0.0]], dtype=np.float32),
        weights=np.ones(1, dtype=np.float32),
    )
    # References where quality_score is 0.0 -> ref_quality_sum is 0
    zero_qual_refs = [
        reference(1, "A", [1.0, 0.0], quality=0.0),
        reference(2, "A", [0.8, 0.6], quality=0.0),
    ]
    result = score_speaker(query, np.array([1.0, 0.0]), zero_qual_refs, "cosine", config)
    # Should fall back to unweighted mean (1.0 + 0.8) / 2 = 0.9, NOT 0.0!
    assert result.reference_evidence == pytest.approx(0.9)
    assert result.score == pytest.approx(0.9)


def test_sub_centers_l2_distance_component_picks_minimum():
    config = SearchConfig(
        metric="cosine",
        rerank_top_m=1,
        reference_evidence_weight=0.0,
        centroid_evidence_weight=1.0,
    )
    query = QueryEmbeddingSet(
        centroid=np.array([1.0, 0.0], dtype=np.float32),
        windows=np.array([[1.0, 0.0]], dtype=np.float32),
        weights=np.ones(1, dtype=np.float32),
    )
    references = [_scoring_reference(1, "A", [1.0, 0.0])]
    # Sub-centers: one close ([1, 0], d=0), one far ([0, 1], d=sqrt(2))
    sub_centers = [
        np.array([1.0, 0.0], dtype=np.float32),
        np.array([0.0, 1.0], dtype=np.float32),
    ]
    result = score_speaker(
        query,
        np.array([0.0, 1.0], dtype=np.float32),
        references,
        "l2",
        config,
        sub_centers=sub_centers,
    )
    # Closest subcenter has distance 0.0 and similarity 1.0
    assert result.centroid_evidence == pytest.approx(1.0)
    assert result.components["l2_distance"] == pytest.approx(0.0)


def test_aggregate_matrix_clamps_zero_top_m():
    from sa_speaker.matching import _aggregate_matrix

    matrix = np.array([[0.8, 0.6], [0.9, 0.4]], dtype=np.float32)
    weights = np.ones(2, dtype=np.float32)
    # top_m = 0 or negative must clamp to 1 and not raise an IndexError
    result = _aggregate_matrix(matrix, weights, top_m=0)
    assert result == pytest.approx((0.8 + 0.9) / 2.0)


def test_metric_scores_opposite_and_orthogonal_vectors():
    config = SearchConfig(metric="hybrid")
    q = np.array([[1.0, 0.0]], dtype=np.float32)
    ortho = np.array([[0.0, 1.0]], dtype=np.float32)
    oppo = np.array([[-1.0, 0.0]], dtype=np.float32)

    cos_ortho, _ = metric_scores(q, ortho, "cosine", config)
    l2_ortho, _ = metric_scores(q, ortho, "l2", config)
    assert cos_ortho[0, 0] == pytest.approx(0.0, abs=1e-6)
    assert l2_ortho[0, 0] == pytest.approx(1.0 - np.sqrt(2.0) / 2.0, abs=1e-6)

    cos_oppo, _ = metric_scores(q, oppo, "cosine", config)
    l2_oppo, _ = metric_scores(q, oppo, "l2", config)
    assert cos_oppo[0, 0] == pytest.approx(-1.0, abs=1e-6)
    assert l2_oppo[0, 0] == pytest.approx(0.0, abs=1e-6)
