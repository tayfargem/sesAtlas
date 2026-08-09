import numpy as np
import pytest

from speaker_recognition.utils.normalization import normalize_l2, normalize_l2_batch


def test_l2_normalization():
    result = normalize_l2(np.array([3.0, 4.0]))
    np.testing.assert_allclose(result, [0.6, 0.8])
    assert result.dtype == np.float32


def test_batch_normalization():
    result = normalize_l2_batch(np.array([[3, 4], [5, 12]], dtype=np.float32))
    np.testing.assert_allclose(np.linalg.norm(result, axis=1), [1, 1])


def test_zero_vector_is_rejected():
    with pytest.raises(ValueError):
        normalize_l2(np.zeros(3))
