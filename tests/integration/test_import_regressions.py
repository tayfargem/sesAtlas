"""Integration guards for importing persisted embeddings safely."""

import numpy as np
import pytest

from speaker_recognition.persistence import SpeakerRepository


def test_imports_from_different_embedding_models_remain_isolated(tmp_path):
    repository = SpeakerRepository(tmp_path / "imports.db")
    try:
        repository.upsert_profile("A", "A", "model-v1", np.array([1.0, 0.0]), 2, [])
        repository.upsert_profile("A", "A", "model-v2", np.array([1.0, 0.0, 0.0]), 3, [])

        assert repository.get_profile("A", "model-v1").dimension == 2
        assert repository.get_profile("A", "model-v2").dimension == 3
    finally:
        repository.close()


def test_corrupt_persisted_vector_is_rejected_with_dimension_error(tmp_path):
    repository = SpeakerRepository(tmp_path / "corrupt.db")
    try:
        repository.add_reference(
            "A",
            "A",
            "model-v1",
            np.array([1.0, 0.0]),
            audio_sha256="audio",
            source_name="a.wav",
            recording_id=None,
            channel_index=0,
            speech_duration_seconds=1.0,
            vad_activity_ratio=1.0,
            clipping_ratio=0.0,
            quality_score=1.0,
        )
        repository.upsert_profile("A", "A", "model-v1", np.array([1.0, 0.0]), 2, [])
        connection = repository.db.connection
        connection.execute(
            "UPDATE speaker_profiles SET dimension = 999 WHERE model_key = 'model-v1'"
        )
        connection.commit()

        with pytest.raises(ValueError, match="dimension"):
            repository.get_profile("A", "model-v1")
    finally:
        repository.close()
