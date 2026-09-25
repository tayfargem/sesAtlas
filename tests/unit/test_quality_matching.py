import numpy as np

from speaker_recognition.config.models import ApplicationConfig, SigmoidCalibrationProfile
from speaker_recognition.domain.models import QueryEmbeddingSet, SpeakerReference
from speaker_recognition.matching import score_speaker


def _reference(
    snr_db: float, activity: float, embedding: np.ndarray | None = None
) -> SpeakerReference:
    return SpeakerReference(
        internal_id=1,
        speaker_internal_id=1,
        speaker_id="A",
        display_name="A",
        embedding=np.asarray(
            embedding if embedding is not None else [1.0, 0.0], dtype=np.float32
        ),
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
    config.search.metric = "cosine"
    config.search.vad_activity_weight = 1.0
    config.search.snr_weight = 1.0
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
    config.search.vad_activity_weight = 0.0
    config.search.snr_weight = 0.0
    unweighted = score_speaker(
        query, np.array([1.0, 0.0]), references, "cosine", config.search
    )

    assert quality_weighted.reference_evidence > unweighted.reference_evidence
    assert quality_weighted.score > 0.99


def test_score_calibration_profiles_are_selected_per_metric():
    config = ApplicationConfig()
    config.search.score_calibration.enabled = False
    config.search.score_calibration.metric_profiles["cosine"] = SigmoidCalibrationProfile(
        enabled=True, sigmoid_a=2.0, sigmoid_b=-0.5
    )
    config.search.score_calibration.metric_profiles["hybrid"] = SigmoidCalibrationProfile(
        enabled=True, sigmoid_a=8.0, sigmoid_b=1.0
    )

    assert config.search.score_calibration.for_metric("cosine").sigmoid_a == 2.0
    assert config.search.score_calibration.for_metric("hybrid").sigmoid_a == 8.0
    assert config.search.score_calibration.for_metric("l2").enabled is False
