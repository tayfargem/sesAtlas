import numpy as np
import pytest

from speaker_recognition.enrollment.sub_centers import generate_sub_centers
from speaker_recognition.utils.normalization import normalize_l2


def _similarity(a, b):
    left = normalize_l2(np.asarray(a, dtype=np.float32))
    right = normalize_l2(np.asarray(b, dtype=np.float32))
    return float(left @ right)


def test_empty_embeddings_return_no_sub_centers():
    assert generate_sub_centers([], [], max_sub_centers=3, split_threshold=0.15) == []


def test_single_embedding_returns_its_normalized_centroid():
    vector = np.array([3.0, 4.0], dtype=np.float32)
    result = generate_sub_centers([vector], [2.0], max_sub_centers=3, split_threshold=0.15)
    assert len(result) == 1
    assert np.linalg.norm(result[0]) == pytest.approx(1.0)
    np.testing.assert_allclose(result[0], normalize_l2(vector), atol=1e-6)


def test_max_sub_centers_one_with_many_references_returns_single_centroid():
    refs = [np.array([1.0, 0.0], dtype=np.float32), np.array([0.0, 1.0], dtype=np.float32)]
    result = generate_sub_centers(refs, [1.0, 1.0], max_sub_centers=1, split_threshold=0.15)
    assert len(result) == 1


def test_two_far_references_split_into_two_sub_centers():
    refs = [
        np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float32),
        np.array([0.0, 1.0, 0.0, 0.0], dtype=np.float32),
    ]
    result = generate_sub_centers(refs, [1.0, 1.0], max_sub_centers=2, split_threshold=0.15)
    assert len(result) == 2
    assert _similarity(result[0], refs[0]) > 0.99
    assert _similarity(result[1], refs[1]) > 0.99
    assert _similarity(result[0], result[1]) < 0.1


def test_close_references_fall_back_to_single_centroid():
    refs = [
        np.array([1.0, 0.0], dtype=np.float32),
        np.array([np.cos(0.1), np.sin(0.1)], dtype=np.float32),
    ]
    result = generate_sub_centers(refs, [1.0, 1.0], max_sub_centers=2, split_threshold=0.15)
    assert len(result) == 1


def test_split_threshold_gates_splitting():
    refs = [
        np.array([1.0, 0.0], dtype=np.float32),
        np.array([np.cos(1.0), np.sin(1.0)], dtype=np.float32),
    ]
    distance = 1.0 - _similarity(refs[0], refs[1])
    below = generate_sub_centers(
        refs, [1.0, 1.0], max_sub_centers=2, split_threshold=distance + 0.01
    )
    at = generate_sub_centers(
        refs, [1.0, 1.0], max_sub_centers=2, split_threshold=distance
    )
    assert len(below) == 1
    assert len(at) == 2


def test_identical_references_do_not_split():
    refs = [np.array([1.0, 0.0, 0.0], dtype=np.float32) for _ in range(5)]
    result = generate_sub_centers(refs, [1.0] * 5, max_sub_centers=8, split_threshold=0.01)
    assert len(result) == 1


def test_max_sub_centers_bounds_output_count():
    rng = np.random.default_rng(7)
    refs = [rng.standard_normal(8).astype(np.float32) for _ in range(10)]
    for maximum in (2, 3, 4):
        result = generate_sub_centers(
            refs, [1.0] * 10, max_sub_centers=maximum, split_threshold=0.15
        )
        assert 1 <= len(result) <= maximum


def test_sub_centers_are_deterministic():
    rng = np.random.default_rng(3)
    refs = [rng.standard_normal(6).astype(np.float32) for _ in range(6)]
    first = generate_sub_centers(refs, [1.0] * 6, max_sub_centers=3, split_threshold=0.2)
    second = generate_sub_centers(refs, [1.0] * 6, max_sub_centers=3, split_threshold=0.2)
    for a, b in zip(first, second, strict=True):
        np.testing.assert_allclose(a, b, atol=1e-6)


def test_every_sub_center_is_l2_normalized():
    rng = np.random.default_rng(11)
    refs = [rng.standard_normal(16).astype(np.float32) for _ in range(8)]
    result = generate_sub_centers(refs, [1.0] * 8, max_sub_centers=4, split_threshold=0.15)
    for vector in result:
        assert np.linalg.norm(vector) == pytest.approx(1.0, abs=1e-5)


def test_duration_weights_tilt_sub_center_toward_longer_reference():
    anchor = np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float32)
    first = np.array([0.0, 1.0, 0.0, 0.0], dtype=np.float32)
    second = np.array([0.0, np.cos(0.3), np.sin(0.3), 0.0], dtype=np.float32)
    refs = [anchor, first, second]
    heavy_first = generate_sub_centers(
        refs, [1.0, 3.0, 1.0], max_sub_centers=2, split_threshold=0.4
    )
    heavy_second = generate_sub_centers(
        refs, [1.0, 1.0, 3.0], max_sub_centers=2, split_threshold=0.4
    )
    cluster_first = max(heavy_first[1:], key=lambda vector: _similarity(vector, first))
    cluster_second = max(heavy_second[1:], key=lambda vector: _similarity(vector, first))
    bias = _similarity(cluster_first, first) - _similarity(cluster_first, second)
    bias_other = _similarity(cluster_second, second) - _similarity(cluster_second, first)
    assert bias > 0.005
    assert bias_other > 0.005


def test_durations_mismatch_is_rejected():
    refs = [np.array([1.0, 0.0], dtype=np.float32), np.array([0.0, 1.0], dtype=np.float32)]
    with pytest.raises(ValueError):
        generate_sub_centers(refs, [1.0], max_sub_centers=2, split_threshold=0.15)