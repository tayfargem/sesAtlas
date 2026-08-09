import numpy as np

from speaker_recognition.enrollment.aggregation import aggregate_embeddings


def test_centroid_aggregation_is_normalized():
    result = aggregate_embeddings([np.array([1, 0]), np.array([0, 1])])
    np.testing.assert_allclose(result, [2**-0.5, 2**-0.5])


def test_duration_weighted_aggregation():
    result = aggregate_embeddings([np.array([1, 0]), np.array([0, 1])], weights=[3.0, 1.0])
    assert result[0] > result[1]
    np.testing.assert_allclose(np.linalg.norm(result), 1.0)
