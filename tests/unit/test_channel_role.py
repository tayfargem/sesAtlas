"""Deterministic unit tests for IVR-based stereo channel role detection and metrics."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from sa_app.benchmark.channel_role import (
    ChannelRoleTrial,
    evaluate_channel_role,
    exact_binomial_p_value_vs_chance,
    render_channel_role_markdown,
    wilson_interval,
)
from sa_core.audio.g711 import lin2ulaw, ulaw2lin
from sa_core.types import AudioData, AudioStream, SpeechSegment
from sa_core.vad.base import VoiceActivityDetector
from sa_speaker.channel_role import (
    detect_our_channel,
    load_reference_embeddings_from_dir,
    load_reference_embeddings_from_repository,
)
from sa_speaker.config import ChannelRoleConfig
from sa_speaker.embedding.fake import DeterministicFakeEmbedder
from sa_speaker.persistence import SpeakerRepository


def _tone(
    freqs: tuple[float, ...],
    duration_seconds: float,
    sample_rate: int = 16000,
    amplitude: float = 0.25,
) -> np.ndarray:
    t = np.linspace(0.0, duration_seconds, int(sample_rate * duration_seconds), endpoint=False)
    signal = np.zeros_like(t, dtype=np.float32)
    for idx, freq in enumerate(freqs, start=1):
        signal += (amplitude / idx) * np.sin(2.0 * np.pi * freq * t).astype(np.float32)
    return np.ascontiguousarray(signal, dtype=np.float32)


class _StubVad(VoiceActivityDetector):
    def __init__(self, segments_by_label: dict[str, list[SpeechSegment]]) -> None:
        self._segments_by_label = segments_by_label

    def detect(self, stream: AudioStream) -> list[SpeechSegment]:
        return list(self._segments_by_label.get(stream.label, []))


def _ivr_voice(duration: float = 4.0, sr: int = 16000) -> np.ndarray:
    return _tone((320.0, 640.0, 960.0), duration, sr)


def _customer_voice(duration: float = 4.0, sr: int = 16000) -> np.ndarray:
    return _tone((1450.0, 2900.0, 4350.0), duration, sr)


def _agent_voice(duration: float = 4.0, sr: int = 16000) -> np.ndarray:
    return _tone((2100.0, 3500.0), duration, sr)


def test_detect_our_channel_left_and_right_with_customer_speech() -> None:
    embedder = DeterministicFakeEmbedder(dimension=16)
    ivr = _ivr_voice(4.0)
    customer = _customer_voice(4.0)
    refs = [embedder.embed(ivr, 16000)]
    cfg = ChannelRoleConfig(enabled=True, min_score=0.80, min_margin=0.10)

    left_audio = AudioData(np.stack([ivr, customer]), 16000)
    res_left = detect_our_channel(left_audio, refs, embedder, cfg)
    assert res_left.decision == "OURS_LEFT"
    assert res_left.our_channel == 0
    assert res_left.customer_channel == 1
    assert res_left.reason == "MATCHED"
    assert res_left.matched_window_seconds is not None
    assert res_left.scope_note == "initial_head_pre_transfer"

    right_audio = AudioData(np.stack([customer, ivr]), 16000)
    res_right = detect_our_channel(right_audio, refs, embedder, cfg)
    assert res_right.decision == "OURS_RIGHT"
    assert res_right.our_channel == 1
    assert res_right.customer_channel == 0
    assert res_right.reason == "MATCHED"


def test_detect_our_channel_when_customer_is_silent_during_ivr() -> None:
    embedder = DeterministicFakeEmbedder(dimension=16)
    ivr = _ivr_voice(4.0)
    silence = np.zeros_like(ivr)
    refs = [embedder.embed(ivr, 16000)]
    cfg = ChannelRoleConfig(enabled=True, min_score=0.80, min_margin=0.10)

    audio = AudioData(np.stack([silence, ivr]), 16000)
    result = detect_our_channel(audio, refs, embedder, cfg)
    assert result.decision == "OURS_RIGHT"
    assert result.our_channel == 1
    assert result.scores[0] is None
    assert result.scores[1] is not None and result.scores[1] >= 0.80


def test_detect_our_channel_finds_ivr_before_agent_speech_in_head() -> None:
    embedder = DeterministicFakeEmbedder(dimension=16)
    ivr = _ivr_voice(3.0)
    agent = _agent_voice(9.0)
    our_side = np.concatenate([ivr, agent])
    customer = _customer_voice(12.0)
    refs = [embedder.embed(ivr, 16000)]
    cfg = ChannelRoleConfig(
        enabled=True,
        head_seconds=15.0,
        window_seconds=3.0,
        window_hop_seconds=1.5,
        max_windows=8,
        min_score=0.85,
        min_margin=0.10,
    )

    audio = AudioData(np.stack([our_side, customer]), 16000)
    result = detect_our_channel(audio, refs, embedder, cfg)
    assert result.decision == "OURS_LEFT"
    assert result.matched_window_seconds == pytest.approx((0.0, 3.0))


def _g711_ulaw_roundtrip(signal: np.ndarray) -> np.ndarray:
    pcm16 = np.clip(signal * 32767.0, -32768.0, 32767.0).astype(np.int16)
    decoded = ulaw2lin(lin2ulaw(pcm16))
    return (decoded.astype(np.float32) / 32768.0).astype(np.float32)


def test_detect_our_channel_survives_g711_and_8khz_resampling() -> None:
    embedder = DeterministicFakeEmbedder(dimension=16)
    ivr_8k = _g711_ulaw_roundtrip(_ivr_voice(4.0, sr=8000))
    cust_8k = _g711_ulaw_roundtrip(_customer_voice(4.0, sr=8000))
    refs = [embedder.embed(_ivr_voice(4.0, sr=16000), 16000)]
    cfg = ChannelRoleConfig(enabled=True, min_score=0.70, min_margin=0.05)

    audio = AudioData(np.stack([cust_8k, ivr_8k]), 8000)
    result = detect_our_channel(audio, refs, embedder, cfg, target_sample_rate=16000)
    assert result.decision == "OURS_RIGHT"
    assert result.our_channel == 1


def test_detect_our_channel_abstains_on_ambiguous_low_conf_and_invalid_inputs() -> None:
    embedder = DeterministicFakeEmbedder(dimension=16)
    ivr = _ivr_voice(4.0)
    customer = _customer_voice(4.0)
    agent = _agent_voice(4.0)
    refs = [embedder.embed(ivr, 16000)]
    cfg = ChannelRoleConfig(enabled=True, min_score=0.90, min_margin=0.10)

    # Dual-mono (identical channels) -> AMBIGUOUS
    dual_mono = AudioData(np.stack([ivr, ivr]), 16000)
    res_dup = detect_our_channel(dual_mono, refs, embedder, cfg)
    assert res_dup.decision == "UNDETERMINED"
    assert res_dup.our_channel is None
    assert res_dup.reason == "AMBIGUOUS"

    # No IVR on either channel -> LOW_CONFIDENCE
    no_ivr = AudioData(np.stack([customer, agent]), 16000)
    res_low = detect_our_channel(no_ivr, refs, embedder, cfg)
    assert res_low.decision == "UNDETERMINED"
    assert res_low.reason == "LOW_CONFIDENCE"

    # Both channels silent -> NO_SPEECH_IN_HEAD
    silent = AudioData(np.zeros((2, 16000 * 4), dtype=np.float32), 16000)
    res_silent = detect_our_channel(silent, refs, embedder, cfg)
    assert res_silent.decision == "UNDETERMINED"
    assert res_silent.reason == "NO_SPEECH_IN_HEAD"

    # Mono input -> MONO_INPUT
    mono = AudioData(ivr.reshape(1, -1), 16000)
    assert detect_our_channel(mono, refs, embedder, cfg).reason == "MONO_INPUT"

    # 3-channel input -> NON_STEREO_INPUT
    three_ch = AudioData(np.stack([ivr, customer, agent]), 16000)
    assert detect_our_channel(three_ch, refs, embedder, cfg).reason == "NON_STEREO_INPUT"

    # Empty / degenerate references -> NO_REFERENCES
    assert (
        detect_our_channel(AudioData(np.stack([ivr, customer]), 16000), [], embedder, cfg).reason
        == "NO_REFERENCES"
    )
    assert (
        detect_our_channel(
            AudioData(np.stack([ivr, customer]), 16000),
            [np.zeros(16, dtype=np.float32)],
            embedder,
            cfg,
        ).reason
        == "NO_REFERENCES"
    )

    # Too short -> TOO_SHORT
    short = AudioData(np.stack([ivr[:4000], customer[:4000]]), 16000)
    assert detect_our_channel(short, refs, embedder, cfg).reason == "TOO_SHORT"


def test_detect_our_channel_uses_vad_segments_when_provided() -> None:
    embedder = DeterministicFakeEmbedder(dimension=16)
    ivr = _ivr_voice(4.0)
    customer = _customer_voice(4.0)
    refs = [embedder.embed(ivr, 16000)]
    cfg = ChannelRoleConfig(enabled=True, min_score=0.80, min_margin=0.10)
    vad = _StubVad(
        {
            "CHANNEL_0": [SpeechSegment(0.5, 3.5)],
            "CHANNEL_1": [],
        }
    )

    audio = AudioData(np.stack([ivr, customer]), 16000)
    result = detect_our_channel(audio, refs, embedder, cfg, vad=vad)
    assert result.decision == "OURS_LEFT"
    assert result.scores[1] is None


def test_load_reference_embeddings_from_dir_and_repository(tmp_path: Path) -> None:
    embedder = DeterministicFakeEmbedder(dimension=16)

    # Missing directory -> []
    assert load_reference_embeddings_from_dir(tmp_path / "missing", embedder) == []

    # Directory with valid + silent clips
    ref_dir = tmp_path / "ivr_refs"
    ref_dir.mkdir()
    sf.write(ref_dir / "ivr_01.wav", _ivr_voice(2.0), 16000)
    sf.write(ref_dir / "silent.wav", np.zeros(16000, dtype=np.float32), 16000)
    loaded = load_reference_embeddings_from_dir(ref_dir, embedder)
    assert len(loaded) == 1
    assert loaded[0].shape == (16,)

    # Repository with and without ROBOT profile
    repo = SpeakerRepository(tmp_path / "speakers.db")
    try:
        assert load_reference_embeddings_from_repository(repo, embedder.model_key) == []
        vec = embedder.embed(_ivr_voice(2.0), 16000)
        repo.upsert_profile(
            "ROBOT",
            "IVR Bot",
            embedder.model_key,
            vec,
            1,
            [("ivr_01.wav", None, 2.0)],
        )
        repo.add_reference(
            "ROBOT",
            "IVR Bot",
            embedder.model_key,
            vec,
            audio_sha256="abc123",
            source_name="ivr_01.wav",
            recording_id=None,
            channel_index=0,
            speech_duration_seconds=2.0,
            vad_activity_ratio=1.0,
            clipping_ratio=0.0,
            quality_score=1.0,
        )
        repo.select_active_references(
            "ROBOT",
            embedder.model_key,
            limit=8,
            quality_weight=0.75,
            diversity_weight=0.25,
        )
        repo_vecs = load_reference_embeddings_from_repository(repo, embedder.model_key)
        assert len(repo_vecs) >= 2
    finally:
        repo.close()


def test_evaluate_channel_role_metrics_and_coin_flip_baselines() -> None:
    trials = [
        *[ChannelRoleTrial(expected_channel=0, predicted_channel=0, reason="MATCHED")] * 8,
        ChannelRoleTrial(expected_channel=1, predicted_channel=0, reason="MATCHED"),
        ChannelRoleTrial(expected_channel=1, predicted_channel=None, reason="LOW_CONFIDENCE"),
        ChannelRoleTrial(expected_channel=None, predicted_channel=None, unusable=True),
    ]
    report = evaluate_channel_role(trials)

    assert report["total_calls"] == 11
    assert report["evaluated_calls"] == 10
    assert report["unusable_calls"] == 1
    assert report["correct_count"] == 8
    assert report["wrong_count"] == 1
    assert report["undetermined_count"] == 1
    assert report["correct_rate"] == pytest.approx(0.8)
    assert report["wrong_rate"] == pytest.approx(0.1)
    assert report["undetermined_rate"] == pytest.approx(0.1)
    assert report["coverage"] == pytest.approx(0.9)
    assert report["selective_accuracy"] == pytest.approx(8 / 9, abs=1e-5)
    assert report["coin_flip_full"] == {
        "correct_rate": 0.5,
        "wrong_rate": 0.5,
        "undetermined_rate": 0.0,
        "selective_accuracy": 0.5,
    }
    assert report["coin_flip_matched_coverage"] == {
        "correct_rate": pytest.approx(0.45),
        "wrong_rate": pytest.approx(0.45),
        "undetermined_rate": pytest.approx(0.1),
        "selective_accuracy": 0.5,
    }
    assert report["undetermined_reasons"] == {"LOW_CONFIDENCE": 1}
    assert report["binomial_p_value_vs_coin_flip"] < 0.05
    assert report["selective_accuracy_ci95"] is not None
    assert report["wrong_rate_upper_ci95"] is not None

    md = render_channel_role_markdown(report)
    assert "Coin flip (full coverage)" in md
    assert "Coin flip (matched coverage)" in md
    assert "80.00%" in md


def test_evaluate_channel_role_empty_and_helpers() -> None:
    assert wilson_interval(0, 0) is None
    assert exact_binomial_p_value_vs_chance(0, 0) is None

    empty = evaluate_channel_role([])
    assert empty["evaluated_calls"] == 0
    assert empty["selective_accuracy"] is None
    assert empty["binomial_p_value_vs_coin_flip"] is None
    assert "n/a" in render_channel_role_markdown(empty)


def test_speaker_engine_process_and_serializer_with_channel_role(tmp_path: Path) -> None:
    from sa_app.api.serializers import processing_payload
    from sa_app.config import load_config
    from sa_app.config.assembly import overlay_config
    from sa_speaker.speaker_engine import create_speaker_engine

    ref_dir = tmp_path / "ivr_refs"
    ref_dir.mkdir()
    ivr = _ivr_voice(4.0)
    customer = _customer_voice(4.0)
    sf.write(ref_dir / "ivr_01.wav", ivr, 16000)

    stereo_path = tmp_path / "call_right_ours.wav"
    sf.write(stereo_path, np.stack([customer, ivr], axis=1), 16000)

    base_demo = load_config("config/demo.yaml")
    enabled_cfg = overlay_config(
        base_demo,
        paths={
            "database": tmp_path / "speakers.db",
            "index": tmp_path / "speakers.faiss",
            "enrollment": tmp_path / "enrollment",
        },
        audio={"channel_mode": "split_channels", "prefer_channel_separation": True},
        channel_role={
            "enabled": True,
            "references_dir": ref_dir,
            "min_score": 0.80,
            "min_margin": 0.10,
        },
    )
    engine = create_speaker_engine(enabled_cfg)
    try:
        standalone = engine.detect_channel_role(stereo_path)
        assert standalone.decision == "OURS_RIGHT"
        assert standalone.our_channel == 1

        processed = engine.process(stereo_path)
        assert processed.channel_mode == "split_channels"
        assert processed.channel_role is not None
        assert processed.channel_role.decision == "OURS_RIGHT"
        assert processed.channel_role.our_channel == 1
        assert processed.channel_role.customer_channel == 0

        roles_by_label = {item.speaker_label: item.channel_role for item in processed.speakers}
        assert roles_by_label == {"CHANNEL_0": "customer", "CHANNEL_1": "ours"}

        payload = processing_payload(processed)
        assert "channelRole" in payload
        assert payload["channelRole"]["decision"] == "OURS_RIGHT"
        assert payload["channelRole"]["ourChannel"] == 1
        assert payload["channelRole"]["customerChannel"] == 0
        assert payload["channelRole"]["scopeNote"] == "initial_head_pre_transfer"
        payload_roles = {item["speakerLabel"]: item["channelRole"] for item in payload["speakers"]}
        assert payload_roles == {"CHANNEL_0": "customer", "CHANNEL_1": "ours"}
    finally:
        engine.close()

    # Disabled by default -> omitted from ProcessingResult and API payload
    disabled_cfg = overlay_config(enabled_cfg, channel_role={"enabled": False})
    engine_off = create_speaker_engine(disabled_cfg)
    try:
        processed_off = engine_off.process(stereo_path)
        assert processed_off.channel_role is None
        assert all(item.channel_role is None for item in processed_off.speakers)
        payload_off = processing_payload(processed_off)
        assert "channelRole" not in payload_off
    finally:
        engine_off.close()


def test_detect_our_channel_suppresses_attenuated_echo_crosstalk() -> None:
    embedder = DeterministicFakeEmbedder(dimension=16)
    ivr = _ivr_voice(4.0)
    # -20 dB acoustic echo of the exact same IVR leaking onto channel 1
    echo = (0.1 * ivr).astype(np.float32)
    refs = [embedder.embed(ivr, 16000)]

    audio = AudioData(np.stack([ivr, echo]), 16000)

    # Without echo guard, amplitude-invariant embeddings tie -> AMBIGUOUS
    cfg_no_guard = ChannelRoleConfig(
        enabled=True, min_score=0.80, min_margin=0.10, echo_attenuation_db=0.0
    )
    res_no_guard = detect_our_channel(audio, refs, embedder, cfg_no_guard)
    assert res_no_guard.decision == "UNDETERMINED"
    assert res_no_guard.reason == "AMBIGUOUS"

    # With default 15 dB echo guard, attenuated crosstalk is suppressed -> OURS_LEFT
    cfg_guarded = ChannelRoleConfig(
        enabled=True, min_score=0.80, min_margin=0.10, echo_attenuation_db=15.0
    )
    res_guarded = detect_our_channel(audio, refs, embedder, cfg_guarded)
    assert res_guarded.decision == "OURS_LEFT"
    assert res_guarded.our_channel == 0
    assert res_guarded.scores[1] is None


def test_speaker_engine_tolerates_one_silent_stereo_channel(tmp_path: Path) -> None:
    from sa_app.config import load_config
    from sa_app.config.assembly import overlay_config
    from sa_speaker.speaker_engine import create_speaker_engine

    ref_dir = tmp_path / "ivr_refs"
    ref_dir.mkdir()
    ivr = _ivr_voice(4.0)
    sf.write(ref_dir / "ivr_01.wav", ivr, 16000)

    stereo_path = tmp_path / "customer_silent.wav"
    sf.write(stereo_path, np.stack([ivr, np.zeros_like(ivr)], axis=1), 16000)

    cfg = overlay_config(
        load_config("config/demo.yaml"),
        paths={
            "database": tmp_path / "speakers.db",
            "index": tmp_path / "speakers.faiss",
            "enrollment": tmp_path / "enrollment",
        },
        audio={"channel_mode": "split_channels", "prefer_channel_separation": True},
        channel_role={
            "enabled": True,
            "references_dir": ref_dir,
            "min_score": 0.80,
            "min_margin": 0.10,
        },
    )
    engine = create_speaker_engine(cfg)
    engine.vad = _StubVad({"CHANNEL_0": [SpeechSegment(0.0, 4.0)], "CHANNEL_1": []})
    try:
        processed = engine.process(stereo_path)
        assert processed.channel_role is not None
        assert processed.channel_role.decision == "OURS_LEFT"
        by_label = {item.speaker_label: item for item in processed.speakers}
        assert by_label["CHANNEL_0"].channel_role == "ours"
        assert by_label["CHANNEL_1"].channel_role == "customer"
        assert by_label["CHANNEL_1"].reason == "NO_SPEECH"
        assert any("CHANNEL_1" in msg for msg in processed.warnings)
    finally:
        engine.close()


def test_speaker_engine_caches_references_dir_and_invalidates_on_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sa_speaker.speaker_engine as engine_mod
    from sa_app.config import load_config
    from sa_app.config.assembly import overlay_config
    from sa_speaker.speaker_engine import create_speaker_engine

    ref_dir = tmp_path / "ivr_refs"
    ref_dir.mkdir()
    ivr = _ivr_voice(4.0)
    customer = _customer_voice(4.0)
    sf.write(ref_dir / "ivr_01.wav", ivr, 16000)

    stereo_path = tmp_path / "call.wav"
    sf.write(stereo_path, np.stack([ivr, customer], axis=1), 16000)

    calls = 0
    real_loader = engine_mod.load_reference_embeddings_from_dir

    def _counting_loader(*args, **kwargs):
        nonlocal calls
        calls += 1
        return real_loader(*args, **kwargs)

    monkeypatch.setattr(engine_mod, "load_reference_embeddings_from_dir", _counting_loader)

    cfg = overlay_config(
        load_config("config/demo.yaml"),
        paths={
            "database": tmp_path / "speakers.db",
            "index": tmp_path / "speakers.faiss",
            "enrollment": tmp_path / "enrollment",
        },
        channel_role={"enabled": True, "references_dir": ref_dir, "min_score": 0.80},
    )
    engine = create_speaker_engine(cfg)
    try:
        assert engine.detect_channel_role(stereo_path).decision == "OURS_LEFT"
        assert engine.detect_channel_role(stereo_path).decision == "OURS_LEFT"
        assert calls == 1

        # Adding a new reference file invalidates the cache
        sf.write(ref_dir / "ivr_02.wav", ivr, 16000)
        assert engine.detect_channel_role(stereo_path).decision == "OURS_LEFT"
        assert calls == 2
    finally:
        engine.close()


def test_load_reference_embeddings_handles_stereo_and_windowing(tmp_path: Path) -> None:
    embedder = DeterministicFakeEmbedder(dimension=16)
    ref_dir = tmp_path / "refs"
    ref_dir.mkdir()
    ivr_long = _ivr_voice(6.0)
    sf.write(
        ref_dir / "stereo_ref.wav", np.stack([np.zeros_like(ivr_long), ivr_long], axis=1), 16000
    )

    vecs = load_reference_embeddings_from_dir(
        ref_dir, embedder, window_seconds=3.0, window_hop_seconds=1.5
    )
    assert len(vecs) == 3
    assert all(v.shape == (16,) for v in vecs)


def test_sweep_channel_role_thresholds_grid() -> None:
    from sa_app.benchmark.channel_role import sweep_channel_role_thresholds

    scored = [
        (0, (0.85, 0.20), False),
        (1, (0.30, 0.72), False),
        (0, (0.60, 0.55), False),  # narrow margin 0.05
        (None, (None, None), True),
    ]
    grid = sweep_channel_role_thresholds(scored, min_scores=(0.50, 0.80), min_margins=(0.04, 0.10))
    assert len(grid) == 4
    loose = next(row for row in grid if row["min_score"] == 0.50 and row["min_margin"] == 0.04)
    strict = next(row for row in grid if row["min_score"] == 0.80 and row["min_margin"] == 0.10)
    assert loose["coverage"] == pytest.approx(1.0)
    assert strict["coverage"] == pytest.approx(1 / 3, abs=1e-5)
