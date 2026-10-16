"""Unit tests for multi-speaker recording registration (0.12.0).

Covers :meth:`EnrollmentService.enroll_recording`, persona id derivation
(``544111_s1``, ``544111_s2`` ...), append/re-use of existing persona ids,
collision fallback, skipped personas, the persona cap, and the GSM split
registration helper.
"""

import re
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pytest

import sa_speaker.enrollment.service as service_module
from sa_core.audio import AudioPreprocessor
from sa_core.config.models import AudioConfig
from sa_core.exceptions import AudioSkippedError, EnrollmentValidationError
from sa_core.types import (
    AudioData,
    AudioStream,
    DiarizedSegment,
    SpeechSegment,
)
from sa_speaker.config import EnrollmentConfig
from sa_speaker.enrollment import EnrollmentService, register_gsm_recordings_split
from sa_speaker.persistence import SpeakerRepository
from sa_speaker.types import SpeakerReference


class _StubEmbedder:
    model_key = "unit_test"

    def embed(self, samples, sample_rate):
        return np.array([1.0, 0.0], dtype=np.float32)


class _PolarizedEmbedder:
    """Maps a window's DC sign to a distinct unit vector, one per voice."""

    model_key = "unit_test"

    def embed(self, samples, sample_rate):
        positive = float(np.mean(samples)) > 0
        return np.array([1.0, 0.0] if positive else [0.0, 1.0], dtype=np.float32)


class _FullStreamVad:
    def detect(self, stream: AudioStream) -> list[SpeechSegment]:
        return [SpeechSegment(0.0, stream.samples.size / stream.sample_rate)]


class _FakeDiarizer:
    def __init__(self, segments):
        self.segments = segments

    def diarize(self, stream):
        return self.segments


def _audio(seconds=12.0, sample_rate=16000) -> AudioData:
    samples = np.zeros((1, int(sample_rate * seconds)), dtype=np.float32)
    return AudioData(samples, sample_rate)


def _stream(audio: AudioData) -> AudioStream:
    return AudioStream("mono", audio.samples[0], audio.sample_rate)


def _config(
    *,
    register_split=True,
    persona_minimum=1.0,
    max_personas=4,
    analysis="tail",
    aggregation="multi_reference",
    store_reference_audio=False,
) -> EnrollmentConfig:
    return EnrollmentConfig(
        register_recordings_split=register_split,
        registration_split_analysis=analysis,
        registration_max_personas=max_personas,
        registration_min_persona_speech_seconds=persona_minimum,
        min_reference_speech_seconds=persona_minimum,
        aggregation=aggregation,
        store_reference_audio=store_reference_audio,
    )


def _build(
    tmp_path,
    *,
    diarizer=None,
    config=None,
    repository=None,
    app_config=None,
):
    audio = _audio()
    preprocessor = MagicMock()
    preprocessor.preprocess.side_effect = lambda value, **kwargs: value
    preprocessor.streams.return_value = [_stream(audio)]
    vad = _FullStreamVad()
    embedder = _StubEmbedder()
    if repository is None:
        repository = MagicMock()
        repository.has_speaker.return_value = False
    search = MagicMock()
    service = EnrollmentService(
        config=config or _config(),
        preprocessor=preprocessor,
        vad=vad,
        embedder=embedder,
        repository=repository,
        search=search,
        audio_store=tmp_path / "stored",
        diarizer=diarizer,
        app_config=app_config,
    )
    source = tmp_path / "544111.wav"
    source.write_bytes(b"recording-bytes")
    return service, audio, source


def _two_persona_diarizer(seconds=12.0):
    half = seconds / 2
    return _FakeDiarizer(
        [
            DiarizedSegment(0.0, half, "SPEAKER_00"),
            DiarizedSegment(half, seconds, "SPEAKER_01"),
        ]
    )


def test_split_registers_persona_ids_ordered_by_speech(tmp_path, monkeypatch):
    service, audio, source = _build(tmp_path, diarizer=_two_persona_diarizer())
    monkeypatch.setattr(service_module, "load_audio", lambda path: audio)

    result = service.enroll_recording("544111", source)

    assert result.recording_id == "544111"
    assert result.split_applied is True
    assert result.detected_speaker_count == 2
    assert [item.speaker_id for item in result.personas] == ["544111_s1", "544111_s2"]
    assert all(item.status == "ENROLLED" for item in result.personas)
    assert all(item.reference_count == 1 for item in result.personas)
    assert result.total_speech_seconds > 0
    assert result.warnings == []
    # centroid aggregation path -> one profile upsert per persona
    assert service.repository.upsert_profile.call_count == 2


def test_single_persona_keeps_plain_recording_id(tmp_path, monkeypatch):
    diarizer = _FakeDiarizer([DiarizedSegment(0.0, 8.0, "SPEAKER_00")])
    service, audio, source = _build(tmp_path, diarizer=diarizer)
    monkeypatch.setattr(service_module, "load_audio", lambda path: audio)

    result = service.enroll_recording("544111", source)

    assert result.split_applied is False
    assert [item.speaker_id for item in result.personas] == ["544111"]
    assert result.personas[0].status == "ENROLLED"


def test_split_disabled_registers_single_speaker(tmp_path, monkeypatch):
    service, audio, source = _build(
        tmp_path,
        diarizer=_two_persona_diarizer(),
        config=_config(register_split=False),
    )
    monkeypatch.setattr(service_module, "load_audio", lambda path: audio)

    result = service.enroll_recording("544111", source)

    assert result.split_applied is False
    assert [item.speaker_id for item in result.personas] == ["544111"]


def test_without_diarizer_falls_back_to_single_speaker(tmp_path, monkeypatch):
    service, audio, source = _build(tmp_path, diarizer=None)
    monkeypatch.setattr(service_module, "load_audio", lambda path: audio)

    result = service.enroll_recording("544111", source)

    assert result.split_applied is False
    assert [item.speaker_id for item in result.personas] == ["544111"]


def test_persona_below_minimum_is_skipped(tmp_path, monkeypatch):
    diarizer = _FakeDiarizer(
        [
            DiarizedSegment(0.0, 4.0, "SPEAKER_00"),
            DiarizedSegment(4.0, 4.5, "SPEAKER_01"),
        ]
    )
    service, audio, source = _build(
        tmp_path,
        diarizer=diarizer,
        config=_config(persona_minimum=2.0),
    )
    monkeypatch.setattr(service_module, "load_audio", lambda path: audio)

    result = service.enroll_recording("544111", source)

    statuses = [item.status for item in result.personas]
    assert statuses == ["ENROLLED", "SKIPPED"]
    assert any("below" in warning for warning in result.warnings)
    skipped = result.personas[1]
    assert skipped.speaker_id == ""
    assert skipped.reference_count == 0


def test_max_personas_caps_registration(tmp_path, monkeypatch):
    diarizer = _FakeDiarizer(
        [
            DiarizedSegment(0.0, 3.0, "D"),
            DiarizedSegment(3.0, 6.0, "A"),
            DiarizedSegment(6.0, 9.0, "E"),
            DiarizedSegment(9.0, 12.0, "B"),
        ]
    )
    service, audio, source = _build(
        tmp_path,
        diarizer=diarizer,
        config=_config(max_personas=2),
    )
    monkeypatch.setattr(service_module, "load_audio", lambda path: audio)

    result = service.enroll_recording("544111", source)

    assert result.detected_speaker_count == 2
    assert [item.speaker_id for item in result.personas] == ["544111_s1", "544111_s2"]
    assert any("most speech" in warning for warning in result.warnings)


def test_missing_file_raises(tmp_path):
    service, _, _ = _build(tmp_path)
    with pytest.raises(EnrollmentValidationError, match="does not exist"):
        service.enroll_recording("544111", tmp_path / "missing.wav")


def test_colliding_persona_id_falls_back_to_unique_suffix(tmp_path, monkeypatch):
    # The candidate id exists but its only reference belongs to a *different*
    # recording -> the id is re-allocated with a random suffix.
    foreign_reference = SpeakerReference(
        internal_id=1,
        speaker_internal_id=1,
        speaker_id="544111_s1",
        display_name=None,
        embedding=np.array([1.0, 0.0], dtype=np.float32),
        model_key="unit_test",
        dimension=2,
        audio_sha256="foreign-hash",
        source_name="999999.wav",
        recording_id="999999",
        channel_index=0,
        speech_duration_seconds=4.0,
        vad_activity_ratio=1.0,
        clipping_ratio=0.0,
        quality_score=0.9,
        active=True,
    )
    repository = MagicMock()
    repository.has_speaker.side_effect = lambda candidate: candidate == "544111_s1"
    repository.list_references.return_value = [foreign_reference]
    service, audio, source = _build(
        tmp_path, diarizer=_two_persona_diarizer(), repository=repository
    )
    monkeypatch.setattr(service_module, "load_audio", lambda path: audio)

    result = service.enroll_recording("544111", source)

    first, second = [item.speaker_id for item in result.personas]
    assert first != "544111_s1" and first.startswith("544111-s1-")
    assert re.match(r"544111-s1-[0-9a-f]{4}", first)
    assert second == "544111_s2"


def test_centroid_mode_reuses_existing_persona_id_when_no_reference_rows(tmp_path, monkeypatch):
    # Centroid aggregation stores no reference rows; the deterministic id
    # pattern itself records ownership, so existing personas are reused.
    repository = MagicMock()
    repository.has_speaker.return_value = True
    repository.list_references.return_value = []
    service, audio, source = _build(
        tmp_path,
        diarizer=_two_persona_diarizer(),
        repository=repository,
        config=_config(aggregation="centroid"),
    )
    monkeypatch.setattr(service_module, "load_audio", lambda path: audio)

    result = service.enroll_recording("544111", source)

    assert [item.speaker_id for item in result.personas] == ["544111_s1", "544111_s2"]


def test_reregistration_reuses_existing_persona_ids(tmp_path, monkeypatch):
    repository = SpeakerRepository(tmp_path / "speakers.db")
    config = _config(persona_minimum=1.0)
    service, audio, first_source = _build(
        tmp_path,
        diarizer=_two_persona_diarizer(),
        config=config,
        repository=repository,
    )
    second_source = tmp_path / "544111-second.wav"
    second_source.write_bytes(b"different-recording-bytes")
    monkeypatch.setattr(service_module, "load_audio", lambda path: audio)

    first = service.enroll_recording("544111", first_source, rebuild_index=False)
    second = service.enroll_recording("544111", second_source, rebuild_index=False)

    assert [item.speaker_id for item in first.personas] == ["544111_s1", "544111_s2"]
    assert [item.speaker_id for item in second.personas] == ["544111_s1", "544111_s2"]
    assert all(item.status == "ENROLLED" for item in second.personas)
    # references were appended to the same persona ids
    for speaker_id in ("544111_s1", "544111_s2"):
        references = repository.list_references("unit_test", speaker_id, active_only=False)
        assert len(references) == 2
        assert {item.recording_id for item in references} == {"544111"}


def test_rerun_with_swapped_ranking_keeps_persona_ids_with_voices(tmp_path, monkeypatch):
    """A rerun's clusters anchor to stored voices, not to duration rank.

    Regression guard for the issues.md persona-drift conflict: re-registering
    a recording used to reuse ``_s1``/``_s2`` purely by speech-duration rank,
    so a rerun whose clustering re-ordered the speakers appended one person's
    voice to another person's persona. The rerun must match each cluster to
    the stored voice of this recording's personas before reusing an id.
    """
    repository = SpeakerRepository(tmp_path / "speakers.db")
    config = _config(persona_minimum=1.0)

    def _service(diarizer):
        preprocessor = MagicMock()
        preprocessor.preprocess.side_effect = lambda value, **kwargs: value
        preprocessor.streams.side_effect = lambda audio: [
            AudioStream("mono", audio.samples[0], audio.sample_rate)
        ]
        return EnrollmentService(
            config=config,
            preprocessor=preprocessor,
            vad=_FullStreamVad(),
            embedder=_PolarizedEmbedder(),
            repository=repository,
            search=MagicMock(),
            audio_store=tmp_path / "stored",
            diarizer=diarizer,
        )

    def _polarized_audio(positive_seconds: float) -> AudioData:
        # Positive-then-negative DC halves: the embedder maps each window to
        # [1, 0] or [0, 1] by sign, so each voice has a distinct fingerprint.
        sample_rate = 16000
        total = int(sample_rate * 12.0)
        samples = np.full((1, total), -0.1, dtype=np.float32)
        samples[0, : int(sample_rate * positive_seconds)] = 0.1
        return AudioData(samples, sample_rate)

    # Run 1: the positive voice speaks 8 s and ranks first -> _s1; the
    # negative voice speaks 4 s -> _s2.
    source_one = tmp_path / "544111-one.wav"
    source_one.write_bytes(b"run-one-bytes")
    monkeypatch.setattr(
        service_module,
        "load_audio",
        lambda path: _polarized_audio(positive_seconds=8.0),
    )
    first = _service(
        _FakeDiarizer(
            [
                DiarizedSegment(0.0, 8.0, "SPEAKER_00"),
                DiarizedSegment(8.0, 12.0, "SPEAKER_01"),
            ]
        )
    ).enroll_recording("544111", source_one, rebuild_index=False)
    assert [item.speaker_id for item in first.personas] == ["544111_s1", "544111_s2"]

    # Rerun: same recording id, but the negative voice now speaks 8 s and
    # ranks first. Duration rank alone would hand it _s1 and merge the two
    # people; the stored voices must keep the ids where they are.
    source_two = tmp_path / "544111-two.wav"
    source_two.write_bytes(b"run-two-bytes")
    monkeypatch.setattr(
        service_module,
        "load_audio",
        lambda path: _polarized_audio(positive_seconds=4.0),
    )
    second = _service(
        _FakeDiarizer(
            [
                DiarizedSegment(0.0, 4.0, "SPEAKER_00"),
                DiarizedSegment(4.0, 12.0, "SPEAKER_01"),
            ]
        )
    ).enroll_recording("544111", source_two, rebuild_index=False)

    assert [item.speaker_id for item in second.personas] == ["544111_s2", "544111_s1"]
    # Both runs appended to the right persona: each id's references stay
    # voice-homogeneous (two references, one per run).
    expected = {"544111_s1": [1.0, 0.0], "544111_s2": [0.0, 1.0]}
    for speaker_id, vector in expected.items():
        references = repository.list_references("unit_test", speaker_id, active_only=False)
        assert len(references) == 2, speaker_id
        for reference in references:
            assert np.allclose(reference.embedding, vector), speaker_id


def test_registration_maps_cropped_persona_segments_to_file_positions(tmp_path, monkeypatch):
    """A tail analysis window crops the recording's head; persona ranges stay file-relative.

    A 12 s recording cropped to its last 4 s starts 8 s into the file, so a
    persona diarized at stream [0, 2) speaks at file [8, 10) — playback seeks
    the original recording, so the crop offset must be folded into the
    recorded segments.
    """
    repository = SpeakerRepository(tmp_path / "speakers.db")
    audio = _audio(12.0)
    service = EnrollmentService(
        config=_config(),
        preprocessor=AudioPreprocessor(
            AudioConfig(analysis_window_origin="tail", analysis_window_seconds=4.0)
        ),
        vad=_FullStreamVad(),
        embedder=_StubEmbedder(),
        repository=repository,
        search=MagicMock(),
        audio_store=tmp_path / "stored",
        diarizer=_two_persona_diarizer(4.0),
    )
    source = tmp_path / "544111.wav"
    source.write_bytes(b"recording-bytes")
    monkeypatch.setattr(service_module, "load_audio", lambda path: audio)

    result = service.enroll_recording("544111", source, rebuild_index=False)

    assert [item.speaker_id for item in result.personas] == ["544111_s1", "544111_s2"]
    first = repository.list_references("unit_test", "544111_s1", active_only=False)
    second = repository.list_references("unit_test", "544111_s2", active_only=False)
    assert first[0].speech_segments[0] == [8.0, 10.0]
    assert second[0].speech_segments[0] == [10.0, 12.0]


def test_registration_records_each_personas_speech_segments(tmp_path, monkeypatch):
    """Each persona's reference row carries the speech ranges (seconds) its
    voiceprint was built from, so playback can seek the original recording
    instead of the service keeping a copy of it."""
    repository = SpeakerRepository(tmp_path / "speakers.db")
    service, audio, source = _build(
        tmp_path,
        diarizer=_two_persona_diarizer(),
        config=_config(),
        repository=repository,
    )
    monkeypatch.setattr(service_module, "load_audio", lambda path: audio)

    result = service.enroll_recording("544111", source, rebuild_index=False)

    for persona in result.personas:
        references = repository.list_references("unit_test", persona.speaker_id, active_only=False)
        assert len(references) == 1
        segments = references[0].speech_segments
        assert segments, f"{persona.speaker_id}: expected speech segments"
        start, end = segments[0]
        assert 0.0 <= start < end <= 12.0
    # The two personas cover the recording's two diarized halves without
    # overlapping each other.
    first = repository.list_references("unit_test", "544111_s1", active_only=False)
    second = repository.list_references("unit_test", "544111_s2", active_only=False)
    assert first[0].speech_segments[0][1] <= second[0].speech_segments[0][0]
    # No audio is copied anywhere.
    assert not service.audio_store.exists() or not any(service.audio_store.rglob("*.wav"))


def test_register_gsm_recordings_split(tmp_path, monkeypatch):
    root = tmp_path / "gsm"
    phone = root / "05559112233"
    phone.mkdir(parents=True)
    (phone / "call1.wav").write_bytes(b"call-one")
    (phone / "call2.wav").write_bytes(b"call-two")
    service, audio, _ = _build(tmp_path, diarizer=_two_persona_diarizer())
    monkeypatch.setattr(service_module, "load_audio", lambda path: audio)

    reports = register_gsm_recordings_split(root, service)

    assert [report.recording_id for report in reports] == [
        "05559112233_call1",
        "05559112233_call2",
    ]
    assert all(report.split_applied for report in reports)
    assert {report.personas[0].speaker_id for report in reports} == {
        "05559112233_call1_s1",
        "05559112233_call2_s1",
    }


def test_register_gsm_recordings_split_ids_nested_recordings_by_phone(tmp_path, monkeypatch):
    """A nested container must not replace the phone number in the recording id.

    Exports commonly keep per-phone files under a `raw_wav_files` container with
    per-folder counters (`0001.wav`); deriving the id from the file's immediate
    parent made two different callers share one recording_id, and the persona
    resolver then merged them into a single speaker.
    """
    root = tmp_path / "gsm"
    for phone in ("05559112233", "05559998877"):
        container = root / phone / "raw_wav_files"
        container.mkdir(parents=True)
        (container / "0001.wav").write_bytes(b"call")
    service, audio, _ = _build(tmp_path, diarizer=_two_persona_diarizer())
    monkeypatch.setattr(service_module, "load_audio", lambda path: audio)

    reports = register_gsm_recordings_split(root, service)

    assert [report.recording_id for report in reports] == [
        "05559112233_0001",
        "05559998877_0001",
    ]
    assert {report.personas[0].speaker_id for report in reports} == {
        "05559112233_0001_s1",
        "05559998877_0001_s1",
    }


def test_register_gsm_recordings_split_honors_phone_selection(tmp_path, monkeypatch):
    root = tmp_path / "gsm"
    keep = root / "05559112233"
    drop = root / "05559998877"
    keep.mkdir(parents=True)
    drop.mkdir(parents=True)
    (keep / "call1.wav").write_bytes(b"keep")
    (drop / "call2.wav").write_bytes(b"drop")
    service, audio, _ = _build(tmp_path, diarizer=_two_persona_diarizer())
    monkeypatch.setattr(service_module, "load_audio", lambda path: audio)

    reports = register_gsm_recordings_split(root, service, selected_phones={"05559112233"})

    assert [report.recording_id for report in reports] == ["05559112233_call1"]


def test_register_gsm_recordings_split_skips_too_short_recordings(tmp_path, monkeypatch):
    """A file the preprocessor rejects is reported and stepped over, not fatal.

    The duration floor is a per-file rule; one 17s call in a folder of normal
    calls must not abandon the whole registration run.
    """
    root = tmp_path / "gsm"
    phone = root / "05559112233"
    phone.mkdir(parents=True)
    (phone / "call1.wav").write_bytes(b"call-one")
    (phone / "call2.wav").write_bytes(b"call-two")
    service, audio, _ = _build(tmp_path, diarizer=_two_persona_diarizer())
    monkeypatch.setattr(
        service_module,
        "load_audio",
        lambda path: AudioData(audio.samples, audio.sample_rate, Path(path)),
    )

    def preprocess(value, **kwargs):
        if value.source.name == "call1.wav":
            raise AudioSkippedError(
                "Audio duration 16.960s is below the minimum 111.000s", code="TOO_SHORT"
            )
        return value

    service.preprocessor.preprocess.side_effect = preprocess

    reports = register_gsm_recordings_split(root, service)

    assert [report.recording_id for report in reports] == [
        "05559112233_call1",
        "05559112233_call2",
    ]
    skipped, enrolled = reports
    assert skipped.personas == []
    assert skipped.detected_speaker_count == 0
    assert skipped.total_speech_seconds == 0.0
    assert "below the minimum" in skipped.warnings[0]
    # The run continued: the next call was still registered.
    assert [item.speaker_id for item in enrolled.personas] == [
        "05559112233_call2_s1",
        "05559112233_call2_s2",
    ]
    assert all(item.status == "ENROLLED" for item in enrolled.personas)


def test_registration_audio_config_tail_and_full():
    base = AudioConfig()
    tail = EnrollmentConfig(
        hard_filtering=False,
        hard_filter_min_seconds=120.0,
        hard_filter_tail_seconds=60.0,
        registration_split_analysis="tail",
    ).registration_audio_config(base)
    assert tail.analysis_window_origin == "tail"
    assert tail.analysis_window_seconds == 60.0
    assert tail.min_file_duration_seconds == max(base.min_file_duration_seconds, 120.0)
    full = EnrollmentConfig(registration_split_analysis="full").registration_audio_config(base)
    assert full is base
    assert full.analysis_window_origin == base.analysis_window_origin


def test_registration_config_rejects_empty_suffix():
    with pytest.raises(ValueError, match="registration_id_suffix"):
        EnrollmentConfig(registration_id_suffix="")


def test_enroll_recording_reports_progress_and_stops_at_persona_boundary(tmp_path, monkeypatch):
    """S2-10 regression guard: the persona loop must offer a checkpoint. A
    callback that raises (what handle.checkpoint does on stop) aborts the
    registration at that boundary instead of running to completion."""
    service, audio, source = _build(tmp_path, diarizer=_two_persona_diarizer())
    monkeypatch.setattr(service_module, "load_audio", lambda path: audio)
    calls: list[tuple[int, int]] = []

    def stopping_cb(done: int, total: int, current: str) -> None:
        calls.append((done, total))
        if len(calls) == 2:
            raise RuntimeError("job-cancelled")

    with pytest.raises(RuntimeError, match="job-cancelled"):
        service.enroll_recording("544111", source, progress_cb=stopping_cb)

    assert calls == [(0, 2), (1, 2)]
    # The second persona never enrolled: nothing reached the repository.
    service.repository.add_reference.assert_not_called()
    service.repository.upsert_profile.assert_not_called()


def test_enroll_recording_reports_progress_without_callback_behaving(tmp_path, monkeypatch):
    service, audio, source = _build(tmp_path, diarizer=_two_persona_diarizer())
    monkeypatch.setattr(service_module, "load_audio", lambda path: audio)
    calls: list[tuple[int, int]] = []

    result = service.enroll_recording(
        "544111", source, progress_cb=lambda done, total, current: calls.append((done, total))
    )

    assert calls == [(0, 2), (1, 2)]
    assert [item.status for item in result.personas] == ["ENROLLED", "ENROLLED"]
