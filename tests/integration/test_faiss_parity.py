import json

import numpy as np
import pytest

faiss = pytest.importorskip("faiss")

from speaker_recognition.domain.models import SpeakerProfile  # noqa: E402
from speaker_recognition.search.faiss_search import FaissSearchBackend  # noqa: E402
from speaker_recognition.search.numpy_search import NumPySearchBackend  # noqa: E402


def test_numpy_faiss_parity_and_persistence(tmp_path):
    profiles = [
        SpeakerProfile(i, f"S{i}", None, np.eye(3, dtype=np.float32)[i - 1], "m", 3, 2, True)
        for i in range(1, 4)
    ]
    numpy_backend = NumPySearchBackend("m", 3)
    faiss_backend = FaissSearchBackend(tmp_path / "index.faiss", "m", 3)
    numpy_backend.rebuild(profiles, 1)
    faiss_backend.rebuild(profiles, 1)
    query = np.array([0.8, 0.5, 0.1], dtype=np.float32)
    expected = numpy_backend.search(query, 3)
    actual = faiss_backend.search(query, 3)
    assert [item.speaker_id for item in expected] == [item.speaker_id for item in actual]
    np.testing.assert_allclose([x.score for x in expected], [x.score for x in actual], atol=1e-6)
    loaded = FaissSearchBackend(tmp_path / "index.faiss", "m", 3)
    loaded.load()
    assert [x.speaker_id for x in loaded.search(query, 3)] == [x.speaker_id for x in expected]

    metadata_path = tmp_path / "index.faiss.json"
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    metadata["model_key"] = "other-model"
    metadata_path.write_text(json.dumps(metadata), encoding="utf-8")
    with pytest.raises(Exception, match="model_key"):
        FaissSearchBackend(tmp_path / "index.faiss", "m", 3).load()
