import numpy as np
import pytest

from speaker_recognition.domain.models import SpeakerProfile
from speaker_recognition.exceptions import EmbeddingDimensionMismatchError
from speaker_recognition.search.numpy_search import NumPySearchBackend


def profile(identifier, speaker_id, vector):
    return SpeakerProfile(identifier, speaker_id, None, np.array(vector), "model", 2, 2, True)


def test_top_k_ordering_and_update_remove():
    backend = NumPySearchBackend("model", 2)
    backend.rebuild([profile(1, "A", [1, 0]), profile(2, "B", [0, 1])])
    assert [item.speaker_id for item in backend.search(np.array([0.9, 0.1]), 2)] == ["A", "B"]
    backend.add_or_update(profile(1, "A", [0, 1]))
    assert backend.search(np.array([0, 1]), 1)[0].speaker_id == "A"
    backend.remove(1)
    assert backend.search(np.array([0, 1]), 1)[0].speaker_id == "B"


def test_dimension_mismatch():
    backend = NumPySearchBackend("model", 2)
    with pytest.raises(EmbeddingDimensionMismatchError):
        backend.search(np.array([1, 2, 3]), 1)
