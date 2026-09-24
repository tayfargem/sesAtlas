"""Deterministic tests for the FAISS search backend.

The module imports cleanly without faiss installed (the dependency is loaded
lazily); the tests below skip when faiss-cpu is unavailable.
"""

import math

import numpy as np
import pytest

from speaker_recognition.config.models import SearchConfig
from speaker_recognition.domain.models import SpeakerProfile
from speaker_recognition.search.faiss_search import FaissSearchBackend


def _backend(tmp_path, l2_transform: str = "exponential", centroid_top_k: int = 1):
    pytest.importorskip("faiss")
    config = SearchConfig(metric="l2", l2_transform=l2_transform, centroid_top_k=centroid_top_k)
    return FaissSearchBackend(tmp_path / "speakers.faiss", "model", 4, config)


def test_centroid_l2_hits_respect_configured_transform(tmp_path):
    backend = _backend(tmp_path)
    profile = SpeakerProfile(
        internal_id=1,
        speaker_id="s1",
        display_name="S One",
        embedding=np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float32),
        model_key="model",
        dimension=4,
        reference_count=1,
        normalized=True,
    )
    backend.rebuild([profile], revision=1)

    sums: dict[str, float] = {}
    weight_sums: dict[str, float] = {}
    query_centroid = np.array([0.0, 1.0, 0.0, 0.0], dtype=np.float32)
    backend._collect_centroid_float_hits(
        backend._centroid_index, query_centroid, "l2", sums, weight_sums
    )

    # Inner product is 0.0 -> Euclidean distance sqrt(2); the exponential
    # transform must be applied, not the default "linear" (which would yield
    # 1 - sqrt(2)/2).
    assert sums.get("s1") == pytest.approx(float(np.exp(-math.sqrt(2.0))))
    assert weight_sums.get("s1") == 1.0