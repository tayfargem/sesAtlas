from __future__ import annotations

import numpy as np
import pytest
from config_factory import updated

import sa_speaker.speaker_engine as engine_module
from sa_core.audio import slice_samples
from sa_core.exceptions import NoSpeechDetectedError
from sa_core.types import (
    AudioData,
    AudioStream,
    DiarizedSegment,
    SpeechSegment,
    StageTiming,
    VadDetectionResult,
)
from sa_speaker.speaker_engine import (
    SpeakerEngine,
    _intersect_diarization,
    _resolve_overlaps,
)
from sa_speaker.types import SpeakerResult


class _Preprocessor:
    def preprocess(self, audio, **kwargs):
        return audio

    def streams(self, audio):
        return [
            AudioStream(f"CHANNEL_{index}", samples, audio.sample_rate, index)
            for index, samples in enumerate(audio.samples)
        ]


class _Vad:
    def __init__(self, segments):
        self.segments = segments

    def detect(self, audio):
        return self.segments


class _DiagnosticVad(_Vad):
    def detect_with_diagnostics(self, audio):
        return VadDetectionResult(self.segments, {"reason_code": "SILENT_INPUT"})


class _Diarizer:
    def __init__(self):
        self.calls = 0

    def diarize(self, audio):
        self.calls += 1
        return [DiarizedSegment(0.0, audio.duration_seconds, "DIARIZED")]


class _Embedder:
    model_key = "unit_test"

    def embed(self, audio, sample_rate):
        return np.array([1.0, 0.0], dtype=np.float32)


class _Identifier:
    def identify_timed(self, embedding, label, segments, metric=None):
        return (
            SpeakerResult(
                speaker_label=label,
                identity=None,
                decision="UNKNOWN",
                similarity=None,
                speech_duration_seconds=sum(item.duration_seconds for item in segments),
                segments=segments,
            ),
            0.0,
            0.0,
        )


def _pipeline(config, vad, diarizer, *, stage_cache_max_entries: int = 8):
    return SpeakerEngine(
        config=config,
        preprocessor=_Preprocessor(),
        vad=vad,
        diarizer=diarizer,
        embedder=_Embedder(),
        identifier=_Identifier(),
        verifier=object(),
        repository=object(),
        stage_cache_max_entries=stage_cache_max_entries,
    )


def test_slice_clamps_segment_to_stream_boundaries():
    stream = AudioStream("mono", np.arange(10, dtype=np.float32), 10)

    result = slice_samples(stream, -0.2, 1.4)

    np.testing.assert_array_equal(result, stream.samples)


def test_diarization_is_intersected_with_active_speech():
    diarized = [DiarizedSegment(0.0, 2.0, "A")]
    speech = [SpeechSegment(0.5, 1.25), SpeechSegment(1.5, 2.5)]

    assert _intersect_diarization(diarized, speech) == [
        DiarizedSegment(0.5, 1.25, "A"),
        DiarizedSegment(1.5, 2.0, "A"),
    ]


def test_overlap_resolution_prefers_total_duration_then_label():
    segments = [
        DiarizedSegment(0.0, 2.0, "B"),
        DiarizedSegment(0.0, 2.0, "A"),
    ]

    assert _resolve_overlaps(segments) == [DiarizedSegment(0.0, 2.0, "A")]


def test_no_speech_raises_domain_error(demo_config):
    pipeline = _pipeline(demo_config, _Vad([]), _Diarizer())
    stream = AudioStream("mono", np.zeros(1600, dtype=np.float32), 16000)

    with pytest.raises(NoSpeechDetectedError, match="No speech"):
        pipeline._segments(stream, False, StageTiming())


def test_no_speech_preserves_vad_diagnostics(demo_config):
    pipeline = _pipeline(demo_config, _DiagnosticVad([]), _Diarizer())
    stream = AudioStream("mono", np.zeros(1600, dtype=np.float32), 16000)

    with pytest.raises(NoSpeechDetectedError) as error:
        pipeline._segments(stream, False, StageTiming())

    assert error.value.diagnostics == {"reason_code": "SILENT_INPUT"}


def test_segments_below_embedding_minimum_are_not_embedded(demo_config):
    demo_config = updated(demo_config, embedding={"min_segment_seconds": 1.0})
    pipeline = _pipeline(demo_config, _Vad([]), _Diarizer())
    stream = AudioStream("mono", np.zeros(1600, dtype=np.float32), 16000)

    with pytest.raises(NoSpeechDetectedError, match="no segment met"):
        pipeline._embed_group(
            stream,
            [DiarizedSegment(0.0, 0.1, "A")],
            StageTiming(),
        )


def test_stereo_processing_bypasses_diarization(demo_config, monkeypatch):
    demo_config = updated(
        demo_config, diarization={"enabled": True}, embedding={"min_segment_seconds": 0.01}
    )
    samples = np.ones((2, 1600), dtype=np.float32)
    monkeypatch.setattr(
        engine_module,
        "load_audio",
        lambda path: AudioData(samples=samples, sample_rate=16000),
    )
    diarizer = _Diarizer()
    pipeline = _pipeline(
        demo_config,
        _Vad([SpeechSegment(0.0, 0.1)]),
        diarizer,
    )

    result = pipeline.process("stereo.wav")

    assert result.diarization_enabled is False
    assert [speaker.speaker_label for speaker in result.speakers] == [
        "CHANNEL_0",
        "CHANNEL_1",
    ]
    assert diarizer.calls == 0


def test_pipeline_load_preprocesses_with_inference_scope(demo_config, monkeypatch):
    calls: list[dict] = []

    class _ScopedPreprocessor:
        def preprocess(self, audio, **kwargs):
            calls.append(kwargs)
            return audio

        def streams(self, audio):
            return [AudioStream("SPEAKER_00", audio.samples[0], audio.sample_rate)]

    audio = AudioData(np.ones((1, 1600), dtype=np.float32), 16000)
    monkeypatch.setattr(engine_module, "load_audio", lambda path: audio)
    pipeline = SpeakerEngine(
        config=demo_config,
        preprocessor=_ScopedPreprocessor(),
        vad=_Vad([SpeechSegment(0.0, 0.1)]),
        diarizer=_Diarizer(),
        embedder=_Embedder(),
        identifier=_Identifier(),
        verifier=object(),
        repository=object(),
    )

    pipeline._load("file.wav", StageTiming())

    assert calls == [{"scope": "inference"}]


def test_diarization_cap_falls_back_to_vad_and_warns(demo_config, monkeypatch):
    demo_config = updated(
        demo_config,
        diarization={"enabled": True, "max_stream_seconds": 0.5},
        embedding={"min_segment_seconds": 0.01},
    )
    samples = np.ones((1, 16000), dtype=np.float32)
    monkeypatch.setattr(
        engine_module, "load_audio", lambda path: AudioData(samples=samples, sample_rate=16000)
    )
    diarizer = _Diarizer()
    pipeline = _pipeline(
        demo_config,
        _Vad([SpeechSegment(0.1, 0.4), SpeechSegment(0.5, 0.9)]),
        diarizer,
    )

    result = pipeline.process("cap.wav")

    assert diarizer.calls == 0
    assert result.diarization_enabled is True
    assert result.warnings
    assert "exceeds diarization.max_stream_seconds" in result.warnings[0]
    assert [speaker.speaker_label for speaker in result.speakers] == ["CHANNEL_0"]


def test_diarization_runs_when_stream_within_cap(demo_config, monkeypatch):
    demo_config = updated(
        demo_config,
        diarization={"enabled": True, "max_stream_seconds": 5.0},
        embedding={"min_segment_seconds": 0.01},
    )
    samples = np.ones((1, 16000), dtype=np.float32)
    monkeypatch.setattr(
        engine_module, "load_audio", lambda path: AudioData(samples=samples, sample_rate=16000)
    )
    diarizer = _Diarizer()
    pipeline = _pipeline(
        demo_config,
        _Vad([SpeechSegment(0.0, 0.9)]),
        diarizer,
    )

    result = pipeline.process("within.wav")

    assert diarizer.calls == 1
    assert result.warnings == []
    assert [speaker.speaker_label for speaker in result.speakers] == ["DIARIZED"]


def test_stage_cache_reuses_decode_and_segments_for_same_file(demo_config, monkeypatch, tmp_path):
    """Same file + config is not re-decoded or re-VADed/diarized on re-query."""
    loaded = {"count": 0}

    def counting_load(path):
        loaded["count"] += 1
        return AudioData(np.ones((1, 16000), dtype=np.float32), 16000)

    monkeypatch.setattr(engine_module, "load_audio", counting_load)
    audio_file = tmp_path / "q.wav"
    audio_file.write_bytes(b"fake-wav-bytes")

    demo_config = updated(
        demo_config,
        diarization={"enabled": True, "max_stream_seconds": 5.0},
    )
    diarizer = _Diarizer()
    pipeline = _pipeline(
        demo_config,
        _Vad([SpeechSegment(0.0, 0.9)]),
        diarizer,
    )

    pipeline.diarize(audio_file)
    pipeline.diarize(audio_file)

    # Audio decoded once across both calls; diarization runs once.
    assert loaded["count"] == 1
    assert diarizer.calls == 1


def test_stage_cache_misses_on_different_file(demo_config, monkeypatch, tmp_path):
    """A different file (different sha256) is decoded independently."""
    loaded = {"count": 0}

    def counting_load(path):
        loaded["count"] += 1
        return AudioData(np.ones((1, 16000), dtype=np.float32), 16000)

    monkeypatch.setattr(engine_module, "load_audio", counting_load)
    file_a = tmp_path / "a.wav"
    file_b = tmp_path / "b.wav"
    file_a.write_bytes(b"content-a")
    file_b.write_bytes(b"content-b")

    demo_config = updated(
        demo_config,
        diarization={"enabled": True, "max_stream_seconds": 5.0},
    )
    diarizer = _Diarizer()
    pipeline = _pipeline(demo_config, _Vad([SpeechSegment(0.0, 0.9)]), diarizer)

    pipeline.diarize(file_a)
    pipeline.diarize(file_b)

    assert loaded["count"] == 2
    assert diarizer.calls == 2


def test_stage_cache_bounded(demo_config, monkeypatch, tmp_path):
    """The stage cache is bounded: evicting the LRU entry re-decodes on reuse."""
    loaded = {"count": 0}

    def counting_load(path):
        loaded["count"] += 1
        return AudioData(np.ones((1, 16000), dtype=np.float32), 16000)

    monkeypatch.setattr(engine_module, "load_audio", counting_load)
    files = [tmp_path / f"f{i}.wav" for i in range(3)]
    for index, path in enumerate(files):
        path.write_bytes(f"content-{index}".encode())

    demo_config = updated(demo_config, diarization={"enabled": True, "max_stream_seconds": 5.0})
    vad = _Vad([SpeechSegment(0.0, 0.9)])
    pipeline = _pipeline(
        demo_config,
        vad,
        _Diarizer(),
        stage_cache_max_entries=2,
    )

    # Two files fit; the third evicts the least-recently-used entry.
    pipeline.diarize(files[0])
    pipeline.diarize(files[1])
    pipeline.diarize(files[2])
    # files[0] was evicted, so revisiting it re-decodes.
    pipeline.diarize(files[0])

    assert loaded["count"] == 4


def test_stage_cache_segments_thread_safe(demo_config, monkeypatch, tmp_path):
    import concurrent.futures

    from sa_core.types import AudioStream, DiarizedSegment
    from sa_speaker.speaker_engine import _StageCache, _StageEntry

    cache = _StageCache(max_entries=4)
    stream = AudioStream(
        label="channel_0",
        samples=np.zeros(16000, dtype=np.float32),
        sample_rate=16000,
    )
    entry = _StageEntry(audio=None, streams=[stream])

    def _worker():
        return cache.segments(
            entry,
            stream,
            allow_diarization=True,
            is_multichannel=False,
            builder=lambda: [DiarizedSegment(0.0, 1.0, "spk1")],
        )

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as executor:
        futures = [executor.submit(_worker) for _ in range(20)]
        results = [f.result() for f in futures]

    assert all(len(r) == 1 and r[0].speaker_label == "spk1" for r in results)
    assert len(entry.segments) == 1
