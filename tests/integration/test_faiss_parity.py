import json

import numpy as np
import pytest

faiss = pytest.importorskip("faiss")

from speaker_recognition.config.models import ApplicationConfig  # noqa: E402
from speaker_recognition.domain.models import SpeakerProfile  # noqa: E402
from speaker_recognition.exceptions import SearchIndexMismatchError  # noqa: E402
from speaker_recognition.persistence import SpeakerRepository  # noqa: E402
from speaker_recognition.search.factory import create_search_backend  # noqa: E402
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


def test_explicit_model_switch_rebuilds_previous_model_index(tmp_path):
    index_path = tmp_path / "speakers.faiss"
    repository = SpeakerRepository(tmp_path / "speakers.db")
    config = ApplicationConfig.model_validate(
        {
            "paths": {"index": index_path},
            "search": {"backend": "faiss", "on_mismatch": "fail"},
        }
    )
    try:
        FaissSearchBackend(index_path, "old_model", 2).rebuild(
            [], repository.catalog_revision
        )

        with pytest.raises(SearchIndexMismatchError, match="model_key"):
            create_search_backend(config, repository, "new_model", 3)

        replacement = create_search_backend(
            config,
            repository,
            "new_model",
            3,
            rebuild_on_mismatch=True,
        )

        assert replacement.model_key == "new_model"
        assert replacement.dimension == 3
        assert replacement.search(np.ones(3, dtype=np.float32), 1) == []
        metadata = json.loads(index_path.with_suffix(".faiss.json").read_text("utf-8"))
        assert metadata["model_key"] == "new_model"
        assert metadata["vector_count"] == 0
    finally:
        repository.close()
