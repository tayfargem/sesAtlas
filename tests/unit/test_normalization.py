import numpy as np
import pytest

from sa_core.utils.normalization import normalize_l2, normalize_l2_batch


def test_l2_normalization():
    result = normalize_l2(np.array([3.0, 4.0]))
    np.testing.assert_allclose(result, [0.6, 0.8])
    assert result.dtype == np.float32


def test_batch_normalization():
    result = normalize_l2_batch(np.array([[3, 4], [5, 12]], dtype=np.float32))
    np.testing.assert_allclose(np.linalg.norm(result, axis=1), [1, 1])


def test_zero_vector_is_rejected():
    with pytest.raises(ValueError, match="zero vector"):
        normalize_l2(np.zeros(3))


def test_nan_vector_is_rejected():
    with pytest.raises(ValueError, match="NaN or Inf"):
        normalize_l2(np.array([np.nan, 1.0, 0.5]))


def test_inf_vector_is_rejected():
    with pytest.raises(ValueError, match="NaN or Inf"):
        normalize_l2(np.array([np.inf, 1.0, 0.5]))


def test_batch_nan_and_inf_rejected():
    with pytest.raises(ValueError, match="NaN or Inf"):
        normalize_l2_batch(np.array([[1.0, 2.0], [np.nan, 1.0]], dtype=np.float32))
    with pytest.raises(ValueError, match="NaN or Inf"):
        normalize_l2_batch(np.array([[1.0, 2.0], [np.inf, 1.0]], dtype=np.float32))


def test_batch_zero_row_rejected():
    with pytest.raises(ValueError, match="zero row"):
        normalize_l2_batch(np.array([[1.0, 2.0], [0.0, 0.0]], dtype=np.float32))


def test_batch_dimension_check():
    with pytest.raises(ValueError, match="two-dimensional matrix"):
        normalize_l2_batch(np.array([1.0, 2.0, 3.0], dtype=np.float32))


def test_l2_unit_norm_precision():
    rng = np.random.default_rng(42)
    vectors = rng.standard_normal((20, 192), dtype=np.float32)
    normalized = normalize_l2_batch(vectors)
    norms = np.linalg.norm(normalized, axis=1)
    np.testing.assert_allclose(norms, np.ones(20, dtype=np.float32), atol=1e-6)
