"""Deterministic unit tests for Score Fusion (CAM++ and ReDimNet2 multi-model fusion)."""

import math

import numpy as np
import pytest

from sa_core.types import SpeechSegment
from sa_speaker.config import (
    EmbeddingConfig,
    IdentificationConfig,
    ScoreFusionConfig,
    SearchConfig,
    VerificationConfig,
)
from sa_speaker.embedding.base import SpeakerEmbedder
from sa_speaker.fusion import (
    FusedSpeakerIdentifier,
    FusedSpeakerVerifier,
    fuse_candidate_scores,
    fuse_scores,
)
from sa_speaker.identification import SpeakerIdentifier, SpeakerVerifier
from sa_speaker.matching import query_from_vector
from sa_speaker.search.numpy_search import NumPySearchBackend
from sa_speaker.speaker_engine import create_speaker_engine
from sa_speaker.types import SpeakerCandidate, SpeakerProfile


class DummyMockEmbedder(SpeakerEmbedder):
    def __init__(self, key: str, dim: int = 192):
        self._key = key
        self._dim = dim

    @property
    def model_key(self) -> str:
        return self._key

    @property
    def dimension(self) -> int:
        return self._dim

    def embed(self, audio: np.ndarray, sample_rate: int) -> np.ndarray:
        v = np.zeros(self._dim, dtype=np.float32)
        v[0] = 1.0
        return v

    def embed_batch(self, audio: list[np.ndarray], sample_rate: int) -> np.ndarray:
        return np.stack([self.embed(a, sample_rate) for a in audio])


# --- Config & Validation Tests ---


def test_score_fusion_config_defaults():
    cfg = ScoreFusionConfig()
    assert cfg.enabled is False
    assert cfg.method == "weighted_mean"
    assert cfg.models == ["campplus", "redimnet2"]
    assert cfg.weights == {"campplus": 0.5, "redimnet2": 0.5}


def test_score_fusion_config_auto_weights():
    cfg = ScoreFusionConfig(models=["campplus", "redimnet2", "ecapa"])
    assert len(cfg.weights) == 3
    assert math.isclose(sum(cfg.weights.values()), 1.0, rel_tol=1e-4)


def test_score_fusion_config_rejects_invalid_weights_sum():
    with pytest.raises(ValueError, match="fusion.weights must sum to 1.0"):
        ScoreFusionConfig(
            models=["campplus", "redimnet2"],
            weights={"campplus": 0.8, "redimnet2": 0.8},
        )


def test_score_fusion_config_rejects_empty_or_unknown_models():
    with pytest.raises(ValueError, match="fusion.models cannot be empty"):
        ScoreFusionConfig(models=[])

    with pytest.raises(ValueError, match="Unknown fusion model"):
        ScoreFusionConfig(models=["unknown_net"])


# --- Mathematical Score Fusion Tests ---


def test_fuse_scores_weighted_mean():
    cfg = ScoreFusionConfig(
        models=["campplus", "redimnet2"],
        weights={"campplus": 0.6, "redimnet2": 0.4},
    )
    scores = {"campplus": 0.80, "redimnet2": 0.70}
    expected = 0.6 * 0.80 + 0.4 * 0.70
    assert math.isclose(fuse_scores(scores, cfg), expected, rel_tol=1e-5)


def test_fuse_scores_logistic():
    cfg = ScoreFusionConfig(
        method="logistic",
        models=["campplus", "redimnet2"],
        logistic_intercept=-2.0,
        logistic_coefficients={"campplus": 2.5, "redimnet2": 1.5},
    )
    scores = {"campplus": 0.8, "redimnet2": 0.6}
    # z = -2.0 + 2.5 * 0.8 + 1.5 * 0.6 = -2.0 + 2.0 + 0.9 = 0.9
    expected = 1.0 / (1.0 + math.exp(-0.9))
    assert math.isclose(fuse_scores(scores, cfg), expected, rel_tol=1e-5)


def test_fuse_scores_min_and_max():
    cfg_min = ScoreFusionConfig(method="min", models=["campplus", "redimnet2"])
    cfg_max = ScoreFusionConfig(method="max", models=["campplus", "redimnet2"])
    scores = {"campplus": 0.85, "redimnet2": 0.65}
    assert fuse_scores(scores, cfg_min) == 0.65
    assert fuse_scores(scores, cfg_max) == 0.85


def test_fuse_scores_nan_safety():
    cfg = ScoreFusionConfig()
    assert math.isnan(fuse_scores({}, cfg))
    assert math.isnan(fuse_scores({"campplus": float("nan"), "redimnet2": 0.8}, cfg))
    assert math.isnan(fuse_scores({"campplus": float("inf"), "redimnet2": 0.8}, cfg))


# --- Candidate Fusion Tests ---


def test_fuse_candidate_scores_ranking():
    cfg = ScoreFusionConfig(
        models=["campplus", "redimnet2"],
        weights={"campplus": 0.5, "redimnet2": 0.5},
    )
    cands_cam = [
        SpeakerCandidate(speaker_id="spk_A", score=0.90, internal_id=1),
        SpeakerCandidate(speaker_id="spk_B", score=0.60, internal_id=2),
    ]
    cands_red = [
        SpeakerCandidate(speaker_id="spk_B", score=0.80, internal_id=2),
        SpeakerCandidate(speaker_id="spk_A", score=0.70, internal_id=1),
    ]

    fused = fuse_candidate_scores({"campplus": cands_cam, "redimnet2": cands_red}, cfg)
    assert len(fused) == 2
    # spk_A: 0.5*0.90 + 0.5*0.70 = 0.80
    # spk_B: 0.5*0.60 + 0.5*0.80 = 0.70
    assert fused[0].speaker_id == "spk_A"
    assert math.isclose(fused[0].score, 0.80, rel_tol=1e-5)
    assert fused[1].speaker_id == "spk_B"
    assert math.isclose(fused[1].score, 0.70, rel_tol=1e-5)
    assert fused[0].score_components["campplus_score"] == 0.90
    assert fused[0].score_components["redimnet2_score"] == 0.70


# --- Verifier & Identifier Tests ---


def test_fused_speaker_verifier():
    cfg = ScoreFusionConfig(
        enabled=True,
        models=["campplus", "redimnet2"],
        weights={"campplus": 0.5, "redimnet2": 0.5},
    )
    v_conf = VerificationConfig(similarity_threshold=0.60)
    s_conf = SearchConfig(metric="cosine")

    verifier_cam = SpeakerVerifier(v_conf, s_conf)
    verifier_red = SpeakerVerifier(v_conf, s_conf)
    fused_verifier = FusedSpeakerVerifier(
        {"campplus": verifier_cam, "redimnet2": verifier_red}, cfg
    )

    # Unit vector query
    vec = np.zeros(192, dtype=np.float32)
    vec[0] = 1.0
    query = query_from_vector(vec)

    prof_a = SpeakerProfile(
        internal_id=1,
        speaker_id="test_spk",
        display_name="Test",
        embedding=vec,
        model_key="campplus",
        dimension=192,
        reference_count=1,
        normalized=True,
    )
    prof_b = SpeakerProfile(
        internal_id=1,
        speaker_id="test_spk",
        display_name="Test",
        embedding=vec,
        model_key="redimnet2",
        dimension=192,
        reference_count=1,
        normalized=True,
    )

    res = fused_verifier.verify(
        "test_spk",
        {"campplus": query, "redimnet2": query},
        {"campplus": prof_a, "redimnet2": prof_b},
    )
    assert res.decision == "ACCEPT"
    assert math.isclose(res.similarity, 1.0, rel_tol=1e-5)
    assert "campplus_score" in res.score_components
    assert "redimnet2_score" in res.score_components


def test_fused_speaker_identifier():
    cfg = ScoreFusionConfig(
        enabled=True,
        models=["campplus", "redimnet2"],
        weights={"campplus": 0.5, "redimnet2": 0.5},
    )
    s_conf = SearchConfig(backend="numpy", metric="cosine")
    id_conf = IdentificationConfig(
        open_set=True, similarity_threshold=0.70, min_top1_top2_margin=0.05
    )

    vec = np.zeros(192, dtype=np.float32)
    vec[0] = 1.0
    prof_cam = SpeakerProfile(
        internal_id=1,
        speaker_id="alice",
        display_name="Alice",
        embedding=vec,
        model_key="campplus",
        dimension=192,
        reference_count=1,
        normalized=True,
    )
    prof_red = SpeakerProfile(
        internal_id=1,
        speaker_id="alice",
        display_name="Alice",
        embedding=vec,
        model_key="redimnet2",
        dimension=192,
        reference_count=1,
        normalized=True,
    )

    search_cam = NumPySearchBackend("campplus", 192, s_conf)
    search_cam.rebuild([prof_cam], revision=1)
    search_red = NumPySearchBackend("redimnet2", 192, s_conf)
    search_red.rebuild([prof_red], revision=1)

    id_cam = SpeakerIdentifier(search_cam, id_conf, top_k=5, default_metric="cosine")
    id_red = SpeakerIdentifier(search_red, id_conf, top_k=5, default_metric="cosine")

    fused_id = FusedSpeakerIdentifier(
        {"campplus": id_cam, "redimnet2": id_red}, cfg, top_k=5, default_metric="cosine"
    )

    query = query_from_vector(vec)
    segments = [SpeechSegment(0.0, 3.0)]
    result = fused_id.identify({"campplus": query, "redimnet2": query}, "stream_0", segments)

    assert result.decision == "MATCH"
    assert result.identity == "alice"
    assert math.isclose(result.similarity, 1.0, rel_tol=1e-5)
    assert result.score_components["campplus_score"] == 1.0
    assert result.score_components["redimnet2_score"] == 1.0


# --- End-to-end SpeakerEngine Integration with Fusion ---


def test_speaker_engine_with_fusion(tmp_path):
    from sa_app.config import ApplicationConfig
    from sa_core.config.models import VadConfig
    from sa_speaker.config import EnrollmentConfig

    db_path = tmp_path / "speakers.db"
    idx_path = tmp_path / "speakers.faiss"

    config = ApplicationConfig(
        paths={"database": db_path, "index": idx_path},
        vad=VadConfig(provider="fake"),
        embedding=EmbeddingConfig(provider="fake"),
        enrollment=EnrollmentConfig(min_total_speech_seconds=2.0),
        fusion=ScoreFusionConfig(
            enabled=True,
            models=["campplus", "redimnet2"],
            weights={"campplus": 0.5, "redimnet2": 0.5},
        ),
        search=SearchConfig(backend="numpy", metric="cosine"),
    )

    engine = create_speaker_engine(config)
    assert engine.is_fusion is True
    assert "campplus" in engine.fusion_embedders
    assert "redimnet2" in engine.fusion_embedders

    # Create dummy audio file
    import soundfile as sf

    audio_path = tmp_path / "sample.wav"
    samples = np.sin(2 * np.pi * 440 * np.linspace(0, 3, 48000, dtype=np.float32))
    sf.write(str(audio_path), samples, 16000)

    # Enroll speaker with fusion (enrolls in both models)
    enroll_res = engine.enroll("speaker_one", [audio_path])
    assert enroll_res.speaker_id == "speaker_one"

    # Verify speaker with fusion
    v_res = engine.verify(audio_path, "speaker_one")
    assert v_res.decision == "ACCEPT"
    assert v_res.similarity is not None
    assert "campplus_score" in v_res.score_components
    assert "redimnet2_score" in v_res.score_components

    # Identify speaker with fusion
    id_res = engine.identify(audio_path)
    assert id_res.decision == "MATCH"
    assert id_res.identity == "speaker_one"

    # Process recording with fusion
    proc_res = engine.process(audio_path)
    assert len(proc_res.speakers) == 1
    assert proc_res.speakers[0].decision == "MATCH"
    assert proc_res.speakers[0].identity == "speaker_one"

    engine.close()
