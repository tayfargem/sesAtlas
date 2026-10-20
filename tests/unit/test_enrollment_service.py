from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pytest

import sa_speaker.enrollment.service as service_module
from sa_core.audio import AudioPreprocessor
from sa_core.config.models import AudioConfig
from sa_core.exceptions import (
    AudioSkippedError,
    EnrollmentValidationError,
    InvalidAudioError,
)
from sa_core.types import (
    AudioData,
    AudioStream,
    SpeechSegment,
)
from sa_core.vad.base import VoiceActivityDetector
from sa_speaker.config import (
    EnrollmentConfig,
    compute_fingerprint,
    extract_extraction_config,
)
from sa_speaker.enrollment.service import EnrollmentService
from sa_speaker.persistence import SpeakerRepository
from sa_speaker.types import SpeakerProfile


class _LengthVad(VoiceActivityDetector):
    """Detects one speech segment spanning the full (possibly truncated) stream."""

    def detect(self, stream: AudioStream) -> list[SpeechSegment]:
        return [SpeechSegment(0.0, stream.samples.size / stream.sample_rate)]


def _profile() -> SpeakerProfile:
    return SpeakerProfile(
        internal_id=1,
        speaker_id="CUSTOMER_001",
        display_name=None,
        embedding=np.array([1.0, 0.0], dtype=np.float32),
        model_key="unit_test",
        dimension=2,
        reference_count=1,
        normalized=True,
    )


def _build_service(tmp_path, config, streams, segments, repository=None):
    preprocessor = MagicMock()
    preprocessor.preprocess.side_effect = lambda audio, **kwargs: audio
    preprocessor.streams.return_value = streams
    vad = MagicMock()
    vad.detect.return_value = segments
    embedder = MagicMock()
    embedder.model_key = "unit_test"
    embedder.embed.return_value = np.array([1.0, 0.0], dtype=np.float32)
    if repository is None:
        repository = MagicMock()
    repository.catalog_revision = 7
    repository.upsert_profile.return_value = _profile()
    search = MagicMock()
    service = EnrollmentService(
        config=config,
        preprocessor=preprocessor,
        vad=vad,
        embedder=embedder,
        repository=repository,
        search=search,
        audio_store=tmp_path / "stored",
    )
    return service, repository, search


def _enrollment_config(
    *,
    store_reference_audio=False,
    minimum=0.1,
    maximum=10.0,
    spread_sampling=None,
    aggregation=None,
):
    if "min_total_speech_seconds" in EnrollmentConfig.model_fields:
        kwargs = dict(
            min_total_speech_seconds=minimum,
            max_total_speech_seconds=maximum,
            store_reference_audio=store_reference_audio,
        )
        if spread_sampling is not None:
            kwargs["spread_sampling"] = spread_sampling
        if aggregation is not None:
            kwargs["aggregation"] = aggregation
        return EnrollmentConfig(**kwargs)
    return EnrollmentConfig(
        min_reference_count=1,
        max_reference_count=5,
        min_speech_seconds_per_reference=minimum,
        store_reference_audio=store_reference_audio,
    )


def test_enrollment_requires_at_least_one_file(tmp_path):
    service, _, _ = _build_service(
        tmp_path,
        _enrollment_config(),
        [],
        [],
    )

    with pytest.raises(EnrollmentValidationError, match="requires"):
        service.enroll("CUSTOMER_001", [])


def test_enrollment_automatically_downmixes_multiple_channels(tmp_path, monkeypatch):
    audio = AudioData(np.zeros((2, 1600), dtype=np.float32), 16000)
    streams = [
        AudioStream("CHANNEL_0", audio.samples[0], 16000, 0),
        AudioStream("CHANNEL_1", audio.samples[1], 16000, 1),
    ]
    service, _, _ = _build_service(
        tmp_path,
        _enrollment_config(),
        streams,
        [SpeechSegment(0.0, 0.1)],
    )
    mono = np.ascontiguousarray(np.mean(audio.samples, axis=0, dtype=np.float32))
    service.preprocessor.merged_stream.return_value = AudioStream("SPEAKER_00", mono, 16000)
    source = tmp_path / "stereo.wav"
    source.write_bytes(b"stereo")
    monkeypatch.setattr(service_module, "load_audio", lambda path: audio)

    result = service.enroll("CUSTOMER_001", [source])

    assert result.status == "ENROLLED"
    processed_stream = service.vad.detect.call_args.args[0]
    assert processed_stream.label == "SPEAKER_00"
    assert processed_stream.samples.ndim == 1


def test_enrollment_cache_separates_channels_of_the_same_file(tmp_path, monkeypatch):
    audio = AudioData(np.zeros((2, 1600), dtype=np.float32), 16000)
    streams = [
        AudioStream("CHANNEL_0", audio.samples[0], 16000, 0),
        AudioStream("CHANNEL_1", audio.samples[1], 16000, 1),
    ]
    service, _, _ = _build_service(
        tmp_path,
        _enrollment_config(),
        streams,
        [SpeechSegment(0.0, 0.1)],
    )
    source = tmp_path / "stereo.wav"
    source.write_bytes(b"stereo")
    monkeypatch.setattr(service_module, "load_audio", lambda path: audio)

    result = service.enroll("CUSTOMER_001", [source, source], channel_indexes=[0, 1])

    assert result.status == "ENROLLED"
    detected = [call.args[0].label for call in service.vad.detect.call_args_list]
    assert detected == ["CHANNEL_0", "CHANNEL_1"]


def test_enrollment_fallback_honors_configured_mono_merge(tmp_path, monkeypatch):
    sample_rate = 16_000
    left = np.zeros((2, sample_rate), dtype=np.float32)
    right = np.zeros((2, sample_rate), dtype=np.float32)
    left[0] = 0.5  # first window louder on channel 0
    right[1] = 0.9  # second window louder on channel 1
    audio = AudioData(np.concatenate((left, right), axis=1), sample_rate, None)
    # split_channels forces a multi-stream file; the fallback path must still
    # apply the configured energy_select merge, not a plain mean.
    preprocessor = AudioPreprocessor(
        AudioConfig(
            channel_mode="split_channels",
            mono_merge="energy_select",
            merge_window_seconds=1.0,
        )
    )
    service, _, _ = _build_service(
        tmp_path,
        _enrollment_config(),
        [],  # unused: the real preprocessor provides the streams
        [SpeechSegment(0.0, 0.1)],
    )
    service.preprocessor = preprocessor
    source = tmp_path / "stereo.wav"
    source.write_bytes(b"stereo")
    monkeypatch.setattr(service_module, "load_audio", lambda path: audio)

    result = service.enroll("CUSTOMER_001", [source])

    assert result.status == "ENROLLED"
    processed_stream = service.vad.detect.call_args.args[0]
    expected = np.concatenate((left[0], right[1]))
    assert processed_stream.label == "SPEAKER_00"
    assert np.allclose(processed_stream.samples, expected)


def test_enrollment_rejects_speech_below_configured_minimum(tmp_path, monkeypatch):
    audio = AudioData(np.zeros((1, 8000), dtype=np.float32), 16000)
    stream = AudioStream("mono", audio.samples[0], 16000)
    service, repository, search = _build_service(
        tmp_path,
        _enrollment_config(minimum=1.0, maximum=10.0),
        [stream],
        [SpeechSegment(0.0, 0.5)],
    )
    source = tmp_path / "short.wav"
    source.write_bytes(b"short")
    monkeypatch.setattr(service_module, "load_audio", lambda path: audio)

    with pytest.raises(EnrollmentValidationError):
        service.enroll("CUSTOMER_001", [source])

    repository.upsert_profile.assert_not_called()
    search.add_or_update.assert_not_called()


def test_enrollment_truncates_speech_beyond_configured_upper_limit(tmp_path, monkeypatch):
    # A speaker with far more audio than the cap (e.g. a GSM side across many long
    # calls) should enroll using only the first `max_total_speech_seconds`, not fail.
    audio = AudioData(np.zeros((1, 3200), dtype=np.float32), 16000)
    stream = AudioStream("mono", audio.samples[0], 16000)
    if "max_total_speech_seconds" in EnrollmentConfig.model_fields:
        config = _enrollment_config(minimum=0.1, maximum=0.25)
        files = [tmp_path / f"call-{index}.wav" for index in range(3)]
    else:
        config = EnrollmentConfig(
            min_reference_count=1,
            max_reference_count=1,
            min_speech_seconds_per_reference=0.1,
        )
        files = [tmp_path / "one.wav", tmp_path / "two.wav"]
    for source in files:
        source.write_bytes(b"audio")
    service, repository, search = _build_service(
        tmp_path,
        config,
        [stream],
        [SpeechSegment(0.0, 0.2)],
    )
    service.vad = _LengthVad()
    monkeypatch.setattr(service_module, "load_audio", lambda path: audio)

    result = service.enroll("CUSTOMER_001", files)

    assert result.reference_count == 2
    assert 0.2 <= result.speech_duration_seconds <= 0.25
    repository.upsert_profile.assert_called_once()
    search.add_or_update.assert_called_once()


def test_successful_enrollment_updates_catalog_and_records_speech_segments(tmp_path, monkeypatch):
    """Enrolment no longer copies audio; the reference row carries the speech
    ranges (seconds) playback seeks to, so a real SpeakerRepository round-trips
    them and nothing is ever written into the audio store."""
    audio = AudioData(np.full((1, 8000), 0.1, dtype=np.float32), 16000)
    stream = AudioStream("mono", audio.samples[0], 16000)
    repository = SpeakerRepository(tmp_path / "speakers.db")
    preprocessor = MagicMock()
    preprocessor.preprocess.side_effect = lambda value, **kwargs: value
    preprocessor.streams.return_value = [stream]
    vad = MagicMock()
    vad.detect.return_value = [SpeechSegment(0.25, 0.75)]
    embedder = MagicMock()
    embedder.model_key = "unit_test"
    embedder.embed.return_value = np.array([1.0, 0.0], dtype=np.float32)
    service = EnrollmentService(
        config=_enrollment_config(store_reference_audio=True),
        preprocessor=preprocessor,
        vad=vad,
        embedder=embedder,
        repository=repository,
        search=MagicMock(),
        audio_store=tmp_path / "stored",
    )
    source = tmp_path / "reference.wav"
    source.write_bytes(b"reference-audio")
    monkeypatch.setattr(service_module, "load_audio", lambda path: audio)

    result = service.enroll("CUSTOMER_001", [source])

    assert result.reference_count == 1
    if hasattr(result, "speech_duration_seconds"):
        assert result.speech_duration_seconds == 0.5
    references = repository.list_references("unit_test", "CUSTOMER_001", active_only=False)
    assert len(references) == 1
    assert references[0].speech_segments == [[0.25, 0.75]]
    assert not (tmp_path / "stored").exists() or not list((tmp_path / "stored").rglob("*"))


def test_enrollment_maps_cropped_segments_back_to_file_positions(tmp_path, monkeypatch):
    """A tail analysis window crops the head; stored ranges stay file-relative.

    A 4 s file cropped to its last 1 s starts 3 s into the file, so speech the
    VAD places at stream time [0.25, 0.75] is file time [3.25, 3.75] —
    playback seeks the original file, so the crop offset must be folded into
    the recorded segments.
    """
    audio = AudioData(np.full((1, 64000), 0.1, dtype=np.float32), 16000)
    repository = SpeakerRepository(tmp_path / "speakers.db")
    vad = MagicMock()
    vad.detect.return_value = [SpeechSegment(0.25, 0.75)]
    embedder = MagicMock()
    embedder.model_key = "unit_test"
    embedder.embed.return_value = np.array([1.0, 0.0], dtype=np.float32)
    service = EnrollmentService(
        config=_enrollment_config(),
        preprocessor=AudioPreprocessor(
            AudioConfig(analysis_window_origin="tail", analysis_window_seconds=1.0)
        ),
        vad=vad,
        embedder=embedder,
        repository=repository,
        search=MagicMock(),
        audio_store=tmp_path / "stored",
    )
    source = tmp_path / "reference.wav"
    source.write_bytes(b"reference-audio")
    monkeypatch.setattr(service_module, "load_audio", lambda path: audio)

    result = service.enroll("CUSTOMER_001", [source])

    assert result.reference_count == 1
    references = repository.list_references("unit_test", "CUSTOMER_001", active_only=False)
    assert references[0].speech_segments == [[3.25, 3.75]]


def test_spread_windows_and_crops_map_back_to_file_positions(tmp_path, monkeypatch):
    """Each spread window's ranges carry the head-crop offset plus the window offset.

    A tail-cropped 4 s file (offset 3 s) sampled in 0.5 s windows: a blip in
    window 0 keeps the round-robin advancing, and the real speech at stream
    [0.6, 0.9) falls in window 1 [0.5, 1.0) — file time [3.5, 4.0) — so the
    recorded range must be [3.6, 3.9): both offsets folded in, not just the
    crop. The blip itself is below the per-record minimum and never enrolls.
    """
    sample_rate = 16000
    audio = AudioData(np.full((1, int(sample_rate * 4.0)), 0.1, dtype=np.float32), sample_rate)
    repository = SpeakerRepository(tmp_path / "speakers.db")
    vad = MagicMock()
    vad.detect.return_value = [SpeechSegment(0.1, 0.14), SpeechSegment(0.6, 0.9)]
    embedder = MagicMock()
    embedder.model_key = "unit_test"
    embedder.embed.return_value = np.array([1.0, 0.0], dtype=np.float32)
    service = EnrollmentService(
        config=EnrollmentConfig(
            min_total_speech_seconds=0.1,
            max_total_speech_seconds=10.0,
            spread_sampling=True,
            spread_window_seconds=0.5,
            spread_per_file_seconds=10.0,
            aggregation="multi_reference",
            min_reference_speech_seconds=0.05,
        ),
        preprocessor=AudioPreprocessor(
            AudioConfig(analysis_window_origin="tail", analysis_window_seconds=1.0)
        ),
        vad=vad,
        embedder=embedder,
        repository=repository,
        search=MagicMock(),
        audio_store=tmp_path / "stored",
    )
    files = [tmp_path / "call-a.wav", tmp_path / "call-b.wav"]
    files[0].write_bytes(b"audio-a")
    files[1].write_bytes(b"audio-b")
    monkeypatch.setattr(service_module, "load_audio", lambda path: audio)

    result = service.enroll("CUSTOMER_001", files)

    references = repository.list_references("unit_test", "CUSTOMER_001", active_only=False)
    assert result.reference_count == len(references) == 2
    for reference in references:
        assert reference.speech_segments == [[3.6, 3.9]]


def test_spread_sampling_round_robins_long_files_up_to_budget(tmp_path, monkeypatch):
    # A GSM-style side with several long calls: speech is sampled round-robin from a
    # fixed window of every file (and wraps to the next window) until the 180s budget.
    sample_rate = 16000
    duration = 100.0
    audio = AudioData(np.zeros((1, int(sample_rate * duration)), dtype=np.float32), sample_rate)
    stream = AudioStream("mono", audio.samples[0], sample_rate)
    config = _enrollment_config(minimum=0.1, maximum=180.0)
    files = [tmp_path / f"call-{index}.wav" for index in range(5)]
    for source in files:
        source.write_bytes(b"audio")
    service, repository, search = _build_service(
        tmp_path,
        config,
        [stream],
        [SpeechSegment(0.0, duration)],
    )
    service.vad = _LengthVad()
    monkeypatch.setattr(service_module, "load_audio", lambda path: audio)

    result = service.enroll("CUSTOMER_001", files)

    # 5 files x 3 windows (12s each) fill the 180s budget -> 15 enrolled samples,
    # proving coverage from every file (a single pass would only yield 5).
    assert result.reference_count == 15
    assert 168.0 <= result.speech_duration_seconds <= 180.0
    repository.upsert_profile.assert_called_once()


def test_spread_sampling_disabled_uses_whole_files_in_order(tmp_path, monkeypatch):
    sample_rate = 16000
    audio = AudioData(np.zeros((1, int(sample_rate * 5.0)), dtype=np.float32), sample_rate)
    stream = AudioStream("mono", audio.samples[0], sample_rate)
    config = _enrollment_config(minimum=0.1, maximum=180.0, spread_sampling=False)
    files = [tmp_path / f"call-{index}.wav" for index in range(5)]
    for source in files:
        source.write_bytes(b"audio")
    service, repository, search = _build_service(
        tmp_path,
        config,
        [stream],
        [SpeechSegment(0.0, 5.0)],
    )
    service.vad = _LengthVad()
    monkeypatch.setattr(service_module, "load_audio", lambda path: audio)

    result = service.enroll("CUSTOMER_001", files)

    assert result.reference_count == 5
    assert result.speech_duration_seconds == pytest.approx(25.0, abs=1e-6)


@pytest.mark.parametrize(
    "bad_file_error",
    [
        InvalidAudioError("malformed or oversized file"),
        AudioSkippedError("recording is too short", code="DURATION"),
    ],
)
def test_enrollment_skips_failed_preprocessing_and_continues(tmp_path, monkeypatch, bad_file_error):
    audio = AudioData(np.ones((1, 8000), dtype=np.float32), 16000)
    stream = AudioStream("mono", audio.samples[0], 16000)
    service, repository, search = _build_service(
        tmp_path,
        _enrollment_config(),
        [stream],
        [SpeechSegment(0.0, 0.5)],
    )
    bad = tmp_path / "bad.wav"
    good = tmp_path / "good.wav"
    bad.write_bytes(b"bad-file")
    good.write_bytes(b"good-file")

    def fake_load(path):
        if Path(path).name == "bad.wav":
            raise bad_file_error
        return audio

    monkeypatch.setattr(service_module, "load_audio", fake_load)

    result = service.enroll("CUSTOMER_001", [bad, good])

    assert result.status == "ENROLLED"
    assert result.reference_count == 1
    assert result.speech_duration_seconds == pytest.approx(0.5)
    assert any("bad.wav" in warning for warning in result.warnings)
    repository.upsert_profile.assert_called_once()
    search.add_or_update.assert_called_once()


def test_enrollment_skips_below_minimum_record_and_continues(tmp_path, monkeypatch):
    audio = AudioData(np.zeros((1, 8000), dtype=np.float32), 16000)
    stream = AudioStream("mono", audio.samples[0], 16000)
    service, repository, search = _build_service(
        tmp_path,
        _enrollment_config(minimum=1.0, maximum=10.0, spread_sampling=False),
        [stream],
        [],
    )
    files = [tmp_path / f"rec-{index}.wav" for index in range(3)]
    for source in files:
        source.write_bytes(b"audio")
    # 0.3s and 0.4s fall either side of the 0.333s per-record minimum; the third
    # record pushes total speech to exactly the configured global minimum.
    service.vad.detect.side_effect = [
        [SpeechSegment(0.0, 0.3)],
        [SpeechSegment(0.0, 0.4)],
        [SpeechSegment(0.0, 0.6)],
    ]
    monkeypatch.setattr(service_module, "load_audio", lambda path: audio)

    result = service.enroll("CUSTOMER_001", files)

    assert result.status == "ENROLLED"
    assert result.reference_count == 2
    assert result.speech_duration_seconds == pytest.approx(1.0)
    assert any("rec-0.wav" in warning for warning in result.warnings)
    assert len(result.warnings) == 1
    repository.upsert_profile.assert_called_once()


def test_enrollment_skips_record_with_no_usable_speech_for_embedding(tmp_path, monkeypatch):
    audio = AudioData(np.ones((1, 8000), dtype=np.float32), 16000)
    stream = AudioStream("mono", audio.samples[0], 16000)
    service, repository, search = _build_service(
        tmp_path,
        _enrollment_config(),
        [stream],
        [SpeechSegment(0.0, 0.5)],
    )
    silent = tmp_path / "silent.wav"
    voiced = tmp_path / "voiced.wav"
    silent.write_bytes(b"silent-file")
    voiced.write_bytes(b"voiced-file")
    service.embedder.embed.side_effect = [
        ValueError("no embeddable windows"),
        np.array([1.0, 0.0], dtype=np.float32),
    ]
    monkeypatch.setattr(service_module, "load_audio", lambda path: audio)

    result = service.enroll("CUSTOMER_001", [silent, voiced])

    assert result.status == "ENROLLED"
    assert result.reference_count == 1
    assert result.speech_duration_seconds == pytest.approx(0.5)
    assert any("silent.wav" in warning for warning in result.warnings)


def test_enrollment_all_records_skipped_raises(tmp_path, monkeypatch):
    audio = AudioData(np.ones((1, 8000), dtype=np.float32), 16000)
    stream = AudioStream("mono", audio.samples[0], 16000)
    service, repository, search = _build_service(
        tmp_path,
        _enrollment_config(),
        [stream],
        [SpeechSegment(0.0, 0.5)],
    )
    bad = tmp_path / "bad.wav"
    bad.write_bytes(b"bad-file")

    def fake_load(path):
        raise InvalidAudioError(f"unreadable: {path}")

    monkeypatch.setattr(service_module, "load_audio", fake_load)

    with pytest.raises(EnrollmentValidationError, match="No usable speech"):
        service.enroll("CUSTOMER_001", [bad])

    repository.upsert_profile.assert_not_called()


def test_with_audio_config_shares_graph_and_rebuilds_preprocessors(demo_config, tmp_path):
    audio = AudioData(np.zeros((1, 8000), dtype=np.float32), 16000)
    stream = AudioStream("mono", audio.samples[0], 16000)
    service, repository, search = _build_service(
        tmp_path, _enrollment_config(), [stream], [SpeechSegment(0.0, 0.1)]
    )

    new_audio = demo_config.audio.model_copy(
        update={"min_file_duration_seconds": 6.0, "analysis_window_origin": "tail"}
    )
    settings = demo_config.model_copy(update={"audio": new_audio})
    clone = service.with_audio_config(new_audio, settings)

    # Heavy components are shared, not rebuilt.
    assert clone.vad is service.vad
    assert clone.embedder is service.embedder
    assert clone.repository is repository
    assert clone.search is search
    assert clone.audio_store == service.audio_store
    assert clone.config is service.config
    # The audio contract is replaced and the fingerprint follows the settings.
    assert isinstance(clone.preprocessor, AudioPreprocessor)
    assert clone.preprocessor.config.min_file_duration_seconds == 6.0
    assert clone.preprocessor.config.analysis_window_origin == "tail"
    assert clone.registration_preprocessor is None
    assert clone.app_config is settings
    assert clone.config_fingerprint == compute_fingerprint(extract_extraction_config(settings))


def test_with_audio_config_rebuilds_registration_preprocessor_when_split_enabled(
    demo_config, tmp_path
):
    audio = AudioData(np.zeros((1, 8000), dtype=np.float32), 16000)
    stream = AudioStream("mono", audio.samples[0], 16000)
    config = _enrollment_config()
    config = config.model_copy(update={"register_recordings_split": True})
    service, _, _ = _build_service(tmp_path, config, [stream], [SpeechSegment(0.0, 0.1)])

    clone = service.with_audio_config(demo_config.audio)

    assert isinstance(clone.registration_preprocessor, AudioPreprocessor)
    assert clone.registration_preprocessor.config.analysis_window_origin == "tail"


def test_with_audio_config_keeps_hard_filter_fold_precedence(demo_config, tmp_path):
    audio = AudioData(np.zeros((1, 8000), dtype=np.float32), 16000)
    stream = AudioStream("mono", audio.samples[0], 16000)
    config = _enrollment_config()
    config = config.model_copy(
        update={
            "hard_filtering": True,
            "hard_filter_min_seconds": 9.0,
            "hard_filter_tail_seconds": 4.0,
        }
    )
    service, _, _ = _build_service(tmp_path, config, [stream], [SpeechSegment(0.0, 0.1)])

    # A quick set below the global floor must not weaken the hard filter.
    new_audio = demo_config.audio.model_copy(update={"min_file_duration_seconds": 1.0})
    clone = service.with_audio_config(new_audio)

    effective = clone.preprocessor.config
    assert effective.min_file_duration_seconds == 9.0
    assert effective.analysis_window_origin == "tail"
    assert effective.analysis_window_seconds == 4.0


def test_centroid_reenrollment_warns_and_honors_rebuild_flag(tmp_path, monkeypatch):
    """Centroid aggregation replaces the stored voiceprint, so a re-enrollment
    must say so in its warnings instead of dropping the previous evidence
    silently, and ``rebuild_index=False`` must suppress the per-speaker index
    rebuild (the batch caller rebuilds once at the end)."""
    audio = AudioData(np.zeros((1, 8000), dtype=np.float32), 16000)
    stream = AudioStream("mono", audio.samples[0], 16000)
    repository = MagicMock(spec=SpeakerRepository)
    service, repository, _ = _build_service(
        tmp_path,
        _enrollment_config(aggregation="centroid"),
        [stream],
        [SpeechSegment(0.0, 0.5)],
        repository=repository,
    )
    repository.get_profile.return_value = _profile()
    rebuild = MagicMock()
    monkeypatch.setattr(service, "rebuild_search_index", rebuild)
    source = tmp_path / "reference.wav"
    source.write_bytes(b"reference-audio")
    monkeypatch.setattr(service_module, "load_audio", lambda path: audio)

    result = service.enroll("CUSTOMER_001", [source], rebuild_index=False)

    assert any("replaces the previous voiceprint" in item for item in result.warnings)
    assert any("1 previously stored sample" in item for item in result.warnings)
    rebuild.assert_not_called()
    repository.delete_references.assert_called_once_with("CUSTOMER_001", "unit_test")

    service.enroll("CUSTOMER_001", [source])

    rebuild.assert_called_once()


def test_purge_speaker_removes_rows_and_retained_audio(tmp_path, monkeypatch):
    """The erasure workflow at the service level: repository rows are purged,
    the speaker's retained reference-audio tree is deleted (the store layout
    is one hashed folder per speaker), and the search index is rebuilt."""
    from hashlib import sha256

    audio = AudioData(np.zeros((1, 8000), dtype=np.float32), 16000)
    stream = AudioStream("mono", audio.samples[0], 16000)
    repository = MagicMock(spec=SpeakerRepository)
    service, repository, _ = _build_service(
        tmp_path,
        _enrollment_config(),
        [stream],
        [SpeechSegment(0.0, 0.5)],
        repository=repository,
    )
    repository.purge_speaker.return_value = {
        "profileCount": 1,
        "referenceCount": 2,
        "sampleCount": 1,
        "subCenterCount": 0,
        "runRowCount": 1,
        "warningCount": 0,
    }
    rebuild = MagicMock()
    monkeypatch.setattr(service, "rebuild_search_index", rebuild)
    folder = service.audio_store / sha256(b"CUSTOMER_001").hexdigest()[:24]
    (folder / "unit_test").mkdir(parents=True)
    (folder / "unit_test" / "a.wav").write_bytes(b"reference-audio")

    summary = service.purge_speaker("CUSTOMER_001")

    repository.purge_speaker.assert_called_once_with("CUSTOMER_001")
    assert summary["audioStoreRemoved"] is True
    assert summary["referenceCount"] == 2
    assert not folder.exists()
    rebuild.assert_called_once()
