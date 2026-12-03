"""Deterministic tests for the FAISS search backend.

The module imports cleanly without faiss installed (the dependency is loaded
lazily); the tests below skip when faiss-cpu is unavailable.
"""

import numpy as np
import pytest

from sa_speaker.config import (
    FaissConfig,
    SearchConfig,
)
from sa_speaker.search.faiss_search import FaissSearchBackend
from sa_speaker.types import SpeakerProfile


def _backend(tmp_path, centroid_top_k: int = 1):
    pytest.importorskip("faiss")
    config = SearchConfig(metric="cosine", centroid_top_k=centroid_top_k)
    return FaissSearchBackend(tmp_path / "speakers.faiss", "model", 4, config)


def _profile(internal_id: int, speaker_id: str, embedding: np.ndarray) -> SpeakerProfile:
    return SpeakerProfile(
        internal_id=internal_id,
        speaker_id=speaker_id,
        display_name=f"S {speaker_id}",
        embedding=embedding,
        model_key="model",
        dimension=4,
        reference_count=1,
        normalized=True,
    )


def _approximate_backend(tmp_path, index_type: str, nlist: int = 64):
    pytest.importorskip("faiss")
    config = SearchConfig(
        metric="cosine",
        centroid_top_k=1,
        faiss=FaissConfig(index_type=index_type, nlist=nlist),
    )
    return FaissSearchBackend(tmp_path / "speakers.faiss", "model", 4, config)


def _three_speakers() -> list[SpeakerProfile]:
    return [
        _profile(1, "s1", np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float32)),
        _profile(2, "s2", np.array([0.0, 1.0, 0.0, 0.0], dtype=np.float32)),
        _profile(3, "s3", np.array([0.0, 0.0, 1.0, 0.0], dtype=np.float32)),
    ]


def test_centroid_float_hits_score_expected_similarity(tmp_path):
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
        backend._centroid_index, query_centroid, "cosine", sums, weight_sums
    )

    assert sums.get("s1") == pytest.approx(0.0)
    assert weight_sums.get("s1") == 1.0


def test_flat_default_descriptor(tmp_path):
    faiss = pytest.importorskip("faiss")
    backend = _approximate_backend(tmp_path, "flat_ip")
    assert backend._index_descriptor() == "flat_ip+binary_flat"
    backend.rebuild(_three_speakers(), revision=1)
    assert isinstance(faiss.downcast_index(backend._index.index), faiss.IndexFlatIP)
    assert isinstance(
        faiss.downcast_IndexBinary(backend._binary_index.index), faiss.IndexBinaryFlat
    )


def test_ivf_flat_rebuild_and_search(tmp_path):
    faiss = pytest.importorskip("faiss")
    backend = _approximate_backend(tmp_path, "ivf_flat")
    backend.rebuild(_three_speakers(), revision=1)

    assert backend._index_descriptor() == "ivf_flat+binary_ivf"
    assert isinstance(faiss.downcast_index(backend._index.index), faiss.IndexIVFFlat)
    assert isinstance(faiss.downcast_IndexBinary(backend._binary_index.index), faiss.IndexBinaryIVF)
    # The catalog holds three speakers, so the effective nlist is 3 and the
    # configured nprobe of 4 must clamp to it rather than exceed the index.
    assert faiss.downcast_index(backend._index.index).nprobe == 3

    candidates = backend.search(np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float32), 1, "cosine")
    assert [c.speaker_id for c in candidates] == ["s1"]


def test_hnsw_rebuild_and_search(tmp_path):
    faiss = pytest.importorskip("faiss")
    backend = _approximate_backend(tmp_path, "hnsw")
    backend.rebuild(_three_speakers(), revision=1)

    assert backend._index_descriptor() == "hnsw+binary_flat"
    assert isinstance(faiss.downcast_index(backend._index.index), faiss.IndexHNSWFlat)
    assert isinstance(
        faiss.downcast_IndexBinary(backend._binary_index.index), faiss.IndexBinaryFlat
    )

    candidates = backend.search(np.array([0.0, 1.0, 0.0, 0.0], dtype=np.float32), 1, "cosine")
    assert [c.speaker_id for c in candidates] == ["s2"]


def test_ivf_flat_nlist_clamps_to_catalog_size(tmp_path):
    faiss = pytest.importorskip("faiss")
    backend = _approximate_backend(tmp_path, "ivf_flat", nlist=64)
    backend.rebuild(_three_speakers(), revision=1)
    assert faiss.downcast_index(backend._index.index).nlist == 3
    assert faiss.downcast_IndexBinary(backend._binary_index.index).nlist == 3


def test_ivf_flat_save_load_roundtrip(tmp_path):
    pytest.importorskip("faiss")
    backend = _approximate_backend(tmp_path, "ivf_flat")
    backend.rebuild(_three_speakers(), revision=7)
    np.testing.assert_allclose(
        backend._centroid_index.reconstruct(1),
        np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float32),
        atol=1e-6,
    )

    loaded = _approximate_backend(tmp_path, "ivf_flat")
    loaded.load()
    assert loaded.index_counts()["reference_count"] == 3
    assert loaded.index_counts()["centroid_count"] == 3
    np.testing.assert_allclose(
        loaded._centroid_index.reconstruct(1),
        np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float32),
        atol=1e-6,
    )
    candidates = loaded.search(np.array([1.0, 0.0, 0.0, 0.0], dtype=np.float32), 1, "cosine")
    assert [c.speaker_id for c in candidates] == ["s1"]


def test_ivf_flat_empty_catalog_rebuild_is_safe(tmp_path):
    pytest.importorskip("faiss")
    backend = _approximate_backend(tmp_path, "ivf_flat")
    backend.rebuild([], revision=0)
    assert backend.index_counts() == {
        "revision": 0,
        "reference_count": 0,
        "centroid_count": 0,
        "sub_center_count": 0,
    }


def test_ivf_flat_metadata_mismatch_detects_reindex(tmp_path):
    pytest.importorskip("faiss")
    from sa_core.exceptions import SearchIndexMismatchError

    backend = _approximate_backend(tmp_path, "ivf_flat")
    backend.rebuild(_three_speakers(), revision=1)

    differing = _approximate_backend(tmp_path, "flat_ip")
    with pytest.raises(SearchIndexMismatchError):
        differing.load()


@pytest.mark.parametrize("transform", ["linear", "exponential", "squared"])
def test_float_similarity_scores_l2_like_numpy_for_every_transform(transform):
    """Backend parity guard: the multi-metric analysis comparison scores the `l2`
    component through whichever backend is configured, so `search.l2_transform` must
    map a cosine score to the same similarity on FAISS as on NumPy. A pinned FAISS
    branch would report two different `l2` columns for one setting.

    Exercises the pure scorer, so it needs no faiss-cpu install to be meaningful.
    """
    from sa_speaker.matching import metric_scores

    config = SearchConfig(metric="cosine", l2_transform=transform)
    query = np.array([[1.0, 0.0, 0.0, 0.0]], dtype=np.float32)
    references = np.array([[0.0, 1.0, 0.0, 0.0]], dtype=np.float32)
    numpy_scores, _ = metric_scores(query, references, "l2", config)
    cosine, _ = metric_scores(query, references, "cosine", config)

    assert FaissSearchBackend._float_similarity(
        float(cosine[0, 0]), "l2", config.l2_transform
    ) == pytest.approx(float(numpy_scores[0, 0]), abs=1e-6)


def test_config_rejects_unreachable_nprobe():
    with pytest.raises(ValueError):
        FaissConfig(index_type="ivf_flat", nlist=4, nprobe=8)


def test_faiss_import_silences_loader_chatter():
    """S1-8 regression guard: the backend's faiss import must not leak the
    loader's instruction-set fallback chatter into the server log.

    Self-proving: the same capture harness first demonstrates that a plain
    (unguarded) faiss import does emit INFO records, so the empty capture
    below is not vacuous.
    """
    import logging
    import sys

    pytest.importorskip("faiss")
    from sa_speaker.search.faiss_search import _import_faiss

    def drop_faiss_modules() -> None:
        for name in [n for n in sys.modules if n == "faiss" or n.startswith("faiss.")]:
            del sys.modules[name]

    loader_logger = logging.getLogger("faiss.loader")
    records: list[logging.LogRecord] = []
    handler = logging.Handler()
    handler.emit = records.append
    prior_level, prior_disabled = loader_logger.level, loader_logger.disabled
    loader_logger.setLevel(logging.INFO)
    loader_logger.addHandler(handler)
    try:
        # 1. Unguarded import: the loader's INFO chatter is captured.
        drop_faiss_modules()
        import faiss  # noqa: F401

        assert records, "expected faiss.loader INFO records on a plain import"
        records.clear()

        # 2. Guarded import: the same chatter stays out of the log.
        drop_faiss_modules()
        module = _import_faiss()
        assert module is not None
        assert records == []
    finally:
        loader_logger.removeHandler(handler)
        loader_logger.setLevel(prior_level)
        loader_logger.disabled = prior_disabled
