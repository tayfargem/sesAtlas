import numpy as np

from speaker_recognition.persistence import SpeakerRepository
from speaker_recognition.utils.speaker_tags import ROBOT_SPEAKER_ID


def test_robot_reserved_id_is_persisted_with_robot_tag(tmp_path):
    repository = SpeakerRepository(tmp_path / "robots.db")
    try:
        repository.upsert_profile(
            ROBOT_SPEAKER_ID, "Telefon robotu", "fake", np.array([1.0, 0.0]), 2, []
        )
        speakers = repository.list_speakers()
        assert speakers[0]["external_id"] == ROBOT_SPEAKER_ID
        assert speakers[0]["speaker_type"] == "ROBOT"

        try:
            repository.set_speaker_type(ROBOT_SPEAKER_ID, "HUMAN")
        except ValueError as exc:
            assert "reserved" in str(exc)
        else:  # pragma: no cover - protects the reserved profile contract
            raise AssertionError("ROBOT profile must remain reserved")
    finally:
        repository.close()
