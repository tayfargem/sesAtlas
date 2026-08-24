import json

import numpy as np
import pytest

faiss = pytest.importorskip("faiss")

from speaker_recognition.config.models import ApplicationConfig, SearchConfig  # noqa: E402
from speaker_recognition.domain.models import SpeakerProfile, SpeakerReference  # noqa: E402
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


@pytest.mark.parametrize("metric", ["cosine", "l2", "hamming", "hybrid"])
def test_multi_reference_numpy_faiss_parity_for_all_metrics(tmp_path, metric):
    config = SearchConfig(
        metric=metric,
        top_k=2,
        reference_top_k=4,
        centroid_top_k=2,
        max_candidate_speakers=2,
    )
    profiles = [
        SpeakerProfile(1, "A", None, np.array([1, 0, 0, 0]), "m", 4, 2, True),
        SpeakerProfile(2, "B", None, np.array([0, 1, 0, 0]), "m", 4, 2, True),
    ]
    references = []
    for identifier, speaker_id, owner, vector in [
        (11, "A", 1, [1, 0, 0, 0]),
        (12, "A", 1, [0.9, 0.1, 0, 0]),
        (21, "B", 2, [0, 1, 0, 0]),
        (22, "B", 2, [0.1, 0.9, 0, 0]),
    ]:
        references.append(
            SpeakerReference(
                identifier,
                owner,
                speaker_id,
                None,
                np.asarray(vector, dtype=np.float32),
                "m",
                4,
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
        )
    numpy_backend = NumPySearchBackend("m", 4, config)
    faiss_backend = FaissSearchBackend(tmp_path / f"{metric}.faiss", "m", 4, config)
    numpy_backend.rebuild(profiles, 1, references)
    faiss_backend.rebuild(profiles, 1, references)

    expected = numpy_backend.search(np.array([1, 0, 0, 0], dtype=np.float32), 2, metric)
    actual = faiss_backend.search(np.array([1, 0, 0, 0], dtype=np.float32), 2, metric)

    assert [item.speaker_id for item in actual] == [item.speaker_id for item in expected]
    np.testing.assert_allclose(
        [item.score for item in actual], [item.score for item in expected], atol=1e-6
    )


def test_stale_index_over_empty_catalog_rebuilds_automatically(tmp_path):
    index_path = tmp_path / "speakers.faiss"
    config = ApplicationConfig.model_validate(
        {
            "paths": {"index": index_path},
            "search": {"backend": "faiss", "on_mismatch": "fail"},
        }
    )
    populated = SpeakerRepository(tmp_path / "populated.db")
    try:
        populated.upsert_profile("A", None, "m", np.array([1.0, 0.0]), 1, [])
        create_search_backend(config, populated, "m", 2)
        metadata = json.loads(index_path.with_suffix(".faiss.json").read_text("utf-8"))
        assert metadata["vector_count"] == 1
    finally:
        populated.close()

    empty = SpeakerRepository(tmp_path / "empty.db")
    try:
        replacement = create_search_backend(config, empty, "m", 2)
        assert replacement.search(np.ones(2, dtype=np.float32), 1) == []
        metadata = json.loads(index_path.with_suffix(".faiss.json").read_text("utf-8"))
        assert metadata["vector_count"] == 0
    finally:
        empty.close()


def test_fail_mismatch_error_is_actionable(tmp_path):
    index_path = tmp_path / "speakers.faiss"
    repository = SpeakerRepository(tmp_path / "speakers.db")
    try:
        repository.upsert_profile("A", None, "m", np.array([1.0, 0.0]), 1, [])
        config = ApplicationConfig.model_validate(
            {
                "paths": {"index": index_path},
                "search": {"backend": "faiss", "on_mismatch": "fail"},
            }
        )
        create_search_backend(config, repository, "m", 2)
        with repository.db.connection as connection:
            connection.execute(
                "UPDATE metadata SET value='999' WHERE key='catalog_revision'"
            )

        with pytest.raises(ValueError, match="search.on_mismatch=rebuild"):
            create_search_backend(config, repository, "m", 2)
    finally:
        repository.close()
