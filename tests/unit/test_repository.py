import numpy as np
import pytest

from speaker_recognition.exceptions import SpeakerNotFoundError
from speaker_recognition.persistence import SpeakerRepository


def test_repository_upsert_list_delete_and_revision(tmp_path):
    repository = SpeakerRepository(tmp_path / "db.sqlite")
    try:
        start = repository.catalog_revision
        profile = repository.upsert_profile(
            "CUSTOMER_1",
            "Customer",
            "model",
            np.array([1.0, 0.0]),
            2,
            [("a.wav", "abc", 2.0), ("b.wav", "def", 2.2)],
        )
        assert profile.speaker_id == "CUSTOMER_1"
        assert repository.catalog_revision == start + 1
        assert repository.list_profiles("model")[0].dimension == 2
        repository.delete_speaker("CUSTOMER_1")
        assert repository.list_speakers() == []
        with pytest.raises(SpeakerNotFoundError):
            repository.get_profile("CUSTOMER_1", "model")
    finally:
        repository.close()


def test_profiles_from_different_models_remain_separate(tmp_path):
    repository = SpeakerRepository(tmp_path / "db.sqlite")
    try:
        repository.upsert_profile("A", None, "m1", np.array([1, 0]), 2, [])
        repository.upsert_profile("A", None, "m2", np.array([1, 0, 0]), 2, [])
        assert repository.get_profile("A", "m1").dimension == 2
        assert repository.get_profile("A", "m2").dimension == 3
    finally:
        repository.close()
