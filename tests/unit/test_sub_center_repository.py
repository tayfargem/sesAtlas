import numpy as np
import pytest

from speaker_recognition.exceptions import EmbeddingDimensionMismatchError, SpeakerNotFoundError
from speaker_recognition.persistence import SpeakerRepository


def _add_reference(repository, speaker_id, index, vector, duration=3.0):
    return repository.add_reference(
        speaker_id,
        None,
        "model",
        vector,
        audio_sha256=f"hash-{speaker_id}-{index}",
        source_name=f"{index}.wav",
        recording_id=None,
        channel_index=0,
        speech_duration_seconds=duration,
        vad_activity_ratio=0.8,
        clipping_ratio=0.0,
        quality_score=0.9,
    )


def _enroll(repository, speaker_id, vectors):
    for index, vector in enumerate(vectors, start=1):
        _add_reference(repository, speaker_id, index, vector)
    return repository.select_active_references(
        speaker_id, "model", limit=len(vectors), quality_weight=0.75, diversity_weight=0.25
    )


def test_upsert_and_load_sub_centers_l2_normalizes_on_write(tmp_path):
    repository = SpeakerRepository(tmp_path / "sub_centers.sqlite")
    try:
        _enroll(repository, "A", [np.array([1.0, 0.0])])
        stored = repository.upsert_sub_centers(
            "A", "model", [np.array([3.0, 4.0], dtype=np.float32)]
        )
        assert stored is True
        profile = repository.get_profile("A", "model")
        assert len(profile.sub_centers) == 1
        np.testing.assert_allclose(
            profile.sub_centers[0], np.array([0.6, 0.8], dtype=np.float32), atol=1e-6
        )
        assert repository.list_profiles("model")[0].sub_centers[0].size == 2
    finally:
        repository.close()


def test_upserting_identical_sub_centers_is_a_no_op(tmp_path):
    repository = SpeakerRepository(tmp_path / "sub_centers_noop.sqlite")
    try:
        _enroll(repository, "A", [np.array([1.0, 0.0])])
        repository.upsert_sub_centers("A", "model", [np.array([1.0, 0.0])])
        revision = repository.catalog_revision
        changed = repository.upsert_sub_centers("A", "model", [np.array([1.0, 0.0])])
        assert changed is False
        assert repository.catalog_revision == revision
    finally:
        repository.close()


def test_select_active_references_drops_stale_sub_centers(tmp_path):
    repository = SpeakerRepository(tmp_path / "sub_centers_stale.sqlite")
    try:
        _enroll(repository, "A", [np.array([1.0, 0.0]), np.array([0.0, 1.0])])
        repository.upsert_sub_centers("A", "model", [np.array([0.7, 0.7])])
        profile = repository.select_active_references(
            "A", "model", limit=2, quality_weight=0.75, diversity_weight=0.25
        )
        assert profile.sub_centers == []
    finally:
        repository.close()


def test_upsert_profile_drops_stale_sub_centers(tmp_path):
    repository = SpeakerRepository(tmp_path / "sub_centers_upsert.sqlite")
    try:
        _enroll(repository, "A", [np.array([1.0, 0.0])])
        repository.upsert_sub_centers("A", "model", [np.array([0.7, 0.7])])
        profile = repository.upsert_profile(
            "A", None, "model", np.array([1.0, 0.0]), 1, [("a.wav", "hash", 1.0)]
        )
        assert profile.sub_centers == []
    finally:
        repository.close()


def test_clear_sub_centers_removes_every_speaker_and_bumps_revision(tmp_path):
    repository = SpeakerRepository(tmp_path / "sub_centers_clear.sqlite")
    try:
        _enroll(repository, "A", [np.array([1.0, 0.0])])
        _enroll(repository, "B", [np.array([0.0, 1.0])])
        repository.upsert_sub_centers("A", "model", [np.array([1.0, 0.0])])
        repository.upsert_sub_centers("B", "model", [np.array([0.0, 1.0])])
        revision = repository.catalog_revision
        deleted = repository.clear_sub_centers("model")
        assert deleted == 2
        assert repository.catalog_revision > revision
        assert repository.get_profile("A", "model").sub_centers == []
        assert repository.get_profile("B", "model").sub_centers == []
    finally:
        repository.close()


def test_sub_center_load_all_profiles_does_not_touch_revision(tmp_path):
    repository = SpeakerRepository(tmp_path / "sub_centers_all.sqlite")
    try:
        _enroll(repository, "A", [np.array([1.0, 0.0]), np.array([0.9, 0.44])])
        repository.upsert_sub_centers("A", "model", [np.array([1.0, 0.0])])
        revision = repository.catalog_revision
        loaded = repository.list_profiles("model")
        assert loaded[0].sub_centers[0].size == 2
        assert repository.catalog_revision == revision
    finally:
        repository.close()


def test_upsert_sub_centers_rejects_dimension_mismatch(tmp_path):
    repository = SpeakerRepository(tmp_path / "sub_centers_dim.sqlite")
    try:
        _enroll(repository, "A", [np.array([1.0, 0.0])])
        with pytest.raises(EmbeddingDimensionMismatchError):
            repository.upsert_sub_centers("A", "model", [np.array([1.0, 0.0, 0.0])])
    finally:
        repository.close()


def test_upsert_sub_centers_requires_an_active_profile(tmp_path):
    repository = SpeakerRepository(tmp_path / "sub_centers_unknown.sqlite")
    try:
        with pytest.raises(SpeakerNotFoundError):
            repository.upsert_sub_centers("GHOST", "model", [np.array([1.0, 0.0])])
    finally:
        repository.close()


def test_ensure_profile_sub_centers_migrates_existing_catalog(tmp_path):
    from speaker_recognition.enrollment.service import ensure_profile_sub_centers

    repository = SpeakerRepository(tmp_path / "sub_centers_migrate.sqlite")
    try:
        _enroll(repository, "A", [np.array([1.0, 0.0]), np.array([0.0, 1.0])])
        _enroll(repository, "B", [np.array([0.7, 0.7])])
        assert repository.get_profile("A", "model").sub_centers == []

        ensure_profile_sub_centers(
            repository, "model", max_sub_centers=3, split_threshold=0.15
        )

        profile_a = repository.get_profile("A", "model")
        profile_b = repository.get_profile("B", "model")
        assert len(profile_a.sub_centers) == 2
        assert len(profile_b.sub_centers) == 1
        revision = repository.catalog_revision
        ensure_profile_sub_centers(
            repository, "model", max_sub_centers=3, split_threshold=0.15
        )
        assert repository.catalog_revision == revision
    finally:
        repository.close()