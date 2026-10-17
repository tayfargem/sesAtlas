import numpy as np
from config_factory import updated

from sa_app.config.assembly import ApplicationConfig
from sa_speaker.config import ScoreCalibrationConfig, SigmoidCalibrationProfile
from sa_speaker.matching import score_speaker
from sa_speaker.types import (
    QueryEmbeddingSet,
    SpeakerReference,
)


def _reference(
    snr_db: float, activity: float, embedding: np.ndarray | None = None
) -> SpeakerReference:
    return SpeakerReference(
        internal_id=1,
        speaker_internal_id=1,
        speaker_id="A",
        display_name="A",
        embedding=np.asarray(embedding if embedding is not None else [1.0, 0.0], dtype=np.float32),
        model_key="fake",
        dimension=2,
        audio_sha256="a",
        source_name="a.wav",
        recording_id=None,
        channel_index=0,
        speech_duration_seconds=10.0,
        vad_activity_ratio=activity,
        clipping_ratio=0.0,
        quality_score=1.0,
        active=True,
        snr_db=snr_db,
    )


def test_reference_quality_uses_vad_activity_and_snr():
    config = ApplicationConfig()
    config = updated(
        config, search={"metric": "cosine", "vad_activity_weight": 1.0, "snr_weight": 1.0}
    )
    query = QueryEmbeddingSet(
        centroid=np.array([1.0, 0.0], dtype=np.float32),
        windows=np.array([[1.0, 0.0]], dtype=np.float32),
        weights=np.array([1.0], dtype=np.float32),
    )

    references = [
        _reference(20.0, 1.0, [1.0, 0.0]),
        _reference(-20.0, 0.2, [0.0, 1.0]),
    ]
    quality_weighted = score_speaker(
        query, np.array([1.0, 0.0]), references, "cosine", config.search
    )
    config = updated(config, search={"vad_activity_weight": 0.0, "snr_weight": 0.0})
    unweighted = score_speaker(query, np.array([1.0, 0.0]), references, "cosine", config.search)

    assert quality_weighted.reference_evidence > unweighted.reference_evidence
    assert quality_weighted.score > 0.99


def test_score_calibration_profiles_are_selected_per_metric():
    calibration = ScoreCalibrationConfig(
        enabled=False,
        metric_profiles={
            **ScoreCalibrationConfig().metric_profiles,
            "cosine": SigmoidCalibrationProfile(enabled=True, sigmoid_a=2.0, sigmoid_b=-0.5),
            "hybrid": SigmoidCalibrationProfile(enabled=True, sigmoid_a=8.0, sigmoid_b=1.0),
        },
    )
    config = ApplicationConfig().model_copy(
        update={
            "search": ApplicationConfig().search.model_copy(
                update={"score_calibration": calibration}
            )
        }
    )

    assert config.search.score_calibration.for_metric("cosine").sigmoid_a == 2.0
    assert config.search.score_calibration.for_metric("hybrid").sigmoid_a == 8.0
    assert config.search.score_calibration.for_metric("l2").enabled is False
