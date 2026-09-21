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
        FaissSearchBackend(index_path, "old_model", 2).rebuild([], repository.catalog_revision)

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
            connection.execute("UPDATE metadata SET value='999' WHERE key='catalog_revision'")

        with pytest.raises(ValueError, match="search.on_mismatch=rebuild"):
            create_search_backend(config, repository, "m", 2)
    finally:
        repository.close()


def test_hybrid_multi_window_numpy_faiss_parity_with_quality_references(tmp_path):
    """Multi-window query + mixed-quality references must agree across backends."""
    rng = np.random.default_rng(20260824)
    dimension = 8

    def unit(vector):
        return np.asarray(vector, dtype=np.float32) / np.linalg.norm(vector)

    base_a = rng.standard_normal(dimension).astype(np.float32)
    base_b = rng.standard_normal(dimension).astype(np.float32)
    base_a /= np.linalg.norm(base_a)
    base_b /= np.linalg.norm(base_b)

    def reference(speaker_base, noise):
        return unit(speaker_base + noise * rng.standard_normal(dimension).astype(np.float32))

    profiles = [
        SpeakerProfile(1, "A", "A", unit(base_a), "m", dimension, 4, True),
        SpeakerProfile(2, "B", "B", unit(base_b), "m", dimension, 2, True),
    ]
    references = []
    specs = [
        (11, 1, "A", base_a, 0.02, 9.0, 0.95, 0.0),
        (12, 1, "A", base_a, 0.06, 7.5, 0.90, 0.0),
        (13, 1, "A", base_a, 0.10, 5.0, 0.85, 0.01),
        (14, 1, "A", base_a, 0.14, 3.0, 0.80, 0.02),
        (21, 2, "B", base_b, 0.03, 8.0, 0.92, 0.0),
        (22, 2, "B", base_b, 0.07, 6.0, 0.88, 0.01),
    ]
    for identifier, internal, speaker_id, base, noise, duration, quality, clipping in specs:
        references.append(
            SpeakerReference(
                identifier,
                internal,
                speaker_id,
                speaker_id,
                reference(base, noise),
                "m",
                dimension,
                f"sha-{identifier}",
                f"ref-{identifier}.wav",
                None,
                0,
                duration,
                max(quality - 0.5, 0.0),
                clipping,
                quality,
                True,
            )
        )

    windows = np.stack(
        [unit(base_a + 0.04 * rng.standard_normal(dimension)) for _ in range(6)]
    ).astype(np.float32)
    weights = np.array([0.5, 1.0, 1.5, 2.0, 1.2, 0.8], dtype=np.float32)
    centroid_vector = windows.mean(axis=0)
    centroid = (centroid_vector / np.linalg.norm(centroid_vector)).astype(np.float32)
    from speaker_recognition.domain.models import QueryEmbeddingSet as QES

    query = QES(
        centroid,
        np.ascontiguousarray(windows, dtype=np.float32),
        weights,
    )

    config = SearchConfig(
        metric="hybrid",
        top_k=2,
        reference_top_k=4,
        centroid_top_k=2,
        max_candidate_speakers=3,
        rerank_top_m=3,
    )
    numpy_backend = NumPySearchBackend("m", dimension, config)
    faiss_backend = FaissSearchBackend(tmp_path / "parity.faiss", "m", dimension, config)
    numpy_backend.rebuild(profiles, 7, references)
    faiss_backend.rebuild(profiles, 7, references)

    expected = numpy_backend.search(query, 2, "hybrid")
    actual = faiss_backend.search(query, 2, "hybrid")

    assert [item.speaker_id for item in actual] == [item.speaker_id for item in expected]
    assert actual[0].speaker_id == "A"
    np.testing.assert_allclose(
        [item.score for item in actual],
        [item.score for item in expected],
        atol=0.02,
    )


def test_numpy_faiss_parity_with_sub_centers(tmp_path):
    dimension = 4
    profiles = [
        SpeakerProfile(
            1, "A", None, np.array([1, 0, 0, 0], dtype=np.float32), "m", dimension, 3, True
        ),
        SpeakerProfile(
            2, "B", None, np.array([0, 1, 0, 0], dtype=np.float32), "m", dimension, 2, True
        ),
    ]
    profiles[0].sub_centers = [
        np.array([1, 0, 0, 0], dtype=np.float32),
        np.array([np.cos(0.4), np.sin(0.4), 0, 0], dtype=np.float32),
    ]
    profiles[1].sub_centers = [np.array([0, 1, 0, 0], dtype=np.float32)]

    def ref(ident, speaker_id, internal, vector):
        return SpeakerReference(
            ident,
            internal,
            speaker_id,
            None,
            np.asarray(vector, dtype=np.float32),
            "m",
            dimension,
            f"sha-{ident}",
            f"{ident}.wav",
            None,
            0,
            5.0,
            1.0,
            0.0,
            1.0,
            True,
        )

    references = [
        ref(11, "A", 1, [1, 0, 0, 0]),
        ref(12, "A", 1, [0.9, 0.44, 0, 0]),
        ref(21, "B", 2, [0, 1, 0, 0]),
    ]
    config = SearchConfig(
        metric="cosine",
        top_k=2,
        reference_top_k=10,
        centroid_top_k=10,
        max_candidate_speakers=10,
    )
    numpy_backend = NumPySearchBackend("m", dimension, config)
    faiss_backend = FaissSearchBackend(tmp_path / "sc.faiss", "m", dimension, config)
    numpy_backend.rebuild(profiles, 1, references)
    faiss_backend.rebuild(profiles, 1, references)
    query = np.array([np.cos(0.3), np.sin(0.3), 0, 0], dtype=np.float32)
    expected = numpy_backend.search(query, 2)
    actual = faiss_backend.search(query, 2)
    assert [item.speaker_id for item in expected] == [item.speaker_id for item in actual]
    np.testing.assert_allclose(
        [item.score for item in expected], [item.score for item in actual], atol=1e-6
    )
    loaded = FaissSearchBackend(tmp_path / "sc.faiss", "m", dimension, config)
    loaded.load()
    loaded_actual = loaded.search(query, 2)
    assert [item.speaker_id for item in loaded_actual] == [item.speaker_id for item in expected]
    np.testing.assert_allclose(
        [item.score for item in loaded_actual], [item.score for item in expected], atol=1e-6
    )
