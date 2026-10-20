"""Unit tests for the owner-anchored folder layout (mixed recordings).

A first-level folder names one owner, but its recordings may hold other parties
(a phone call). The owner is the cluster present in the most recordings; every
other cluster is reported as skipped instead of contaminating the profile.
"""

from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pytest

import sa_speaker.enrollment.service as service_module
from sa_core.audio import AudioPreprocessor
from sa_core.config.models import AudioConfig
from sa_core.exceptions import EnrollmentValidationError
from sa_core.types import AudioData, AudioStream, DiarizedSegment, SpeechSegment
from sa_speaker.config import EnrollmentConfig
from sa_speaker.enrollment import EnrollmentService, enroll_owner_batch
from sa_speaker.enrollment.owner import cluster_embeddings, select_owner_cluster
from sa_speaker.persistence import SpeakerRepository


class _PolarityEmbedder:
    """Voiceprints keyed to the sign of the audio: +voice and -voice separate."""

    model_key = "unit_test"

    def embed(self, samples, sample_rate):
        if float(np.mean(samples)) > 0:
            return np.array([1.0, 0.0], dtype=np.float32)
        return np.array([0.0, 1.0], dtype=np.float32)


class _FullStreamVad:
    def detect(self, stream: AudioStream) -> list[SpeechSegment]:
        return [SpeechSegment(0.0, stream.samples.size / stream.sample_rate)]


class _MixedDiarizer:
    """A positive-only recording is one speaker; a mixed one is two halves."""

    def diarize(self, stream):
        seconds = stream.samples.size / stream.sample_rate
        if bool(np.all(stream.samples > 0)):
            return [DiarizedSegment(0.0, seconds, "SPEAKER_00")]
        half = seconds / 2
        return [
            DiarizedSegment(0.0, half, "SPEAKER_00"),
            DiarizedSegment(half, seconds, "SPEAKER_01"),
        ]


def _mixed(seconds=8.0, sample_rate=16000) -> AudioData:
    half = int(sample_rate * seconds / 2)
    samples = np.concatenate(
        [
            np.full(half, 0.5, dtype=np.float32),
            np.full(int(sample_rate * seconds) - half, -0.5, dtype=np.float32),
        ]
    )
    return AudioData(samples.reshape(1, -1), sample_rate)


def _positive(seconds=8.0, sample_rate=16000) -> AudioData:
    samples = np.full(int(sample_rate * seconds), 0.5, dtype=np.float32)
    return AudioData(samples.reshape(1, -1), sample_rate)


def _config(
    *,
    min_total=5.0,
    persona_minimum=1.0,
    aggregation="multi_reference",
    store_reference_audio=False,
):
    return EnrollmentConfig(
        min_total_speech_seconds=min_total,
        max_total_speech_seconds=180.0,
        min_reference_speech_seconds=persona_minimum,
        registration_min_persona_speech_seconds=persona_minimum,
        registration_max_personas=4,
        aggregation=aggregation,
        store_reference_audio=store_reference_audio,
    )


def _build(tmp_path, *, repository=None, config=None, diarizer=None):
    preprocessor = MagicMock()
    preprocessor.preprocess.side_effect = lambda value, **kwargs: value
    preprocessor.streams.side_effect = lambda audio: [
        AudioStream("mono", audio.samples[0], audio.sample_rate)
    ]
    if repository is None:
        repository = MagicMock()
    service = EnrollmentService(
        config=config or _config(),
        preprocessor=preprocessor,
        vad=_FullStreamVad(),
        embedder=_PolarityEmbedder(),
        repository=repository,
        search=MagicMock(),
        audio_store=tmp_path / "stored",
        diarizer=diarizer,
    )
    return service


def _write(path: Path, payload: bytes = b"recording-bytes") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)
    return path


def test_cluster_embeddings_groups_similar_and_separates_distinct():
    embeddings = [
        np.array([1.0, 0.0]),
        np.array([0.0, 1.0]),
        np.array([0.9, 0.1]),
        np.array([0.1, 0.9]),
    ]

    clusters = cluster_embeddings(embeddings, similarity_threshold=0.5)

    assert clusters == [[0, 2], [1, 3]]


def test_select_owner_cluster_prefers_the_party_in_the_most_recordings():
    clusters = [[0, 1], [2]]
    file_indexes = [0, 1, 0]
    speech_seconds = [4.0, 4.0, 30.0]

    assert select_owner_cluster(clusters, file_indexes, speech_seconds) == 0


def test_select_owner_cluster_ties_break_on_speech_then_order():
    clusters = [[0], [1]]
    file_indexes = [0, 0]
    speech_seconds = [3.0, 9.0]

    # Both clusters appear in one recording; the more spoken one wins.
    assert select_owner_cluster(clusters, file_indexes, speech_seconds) == 1

    # Equal speech: the earliest cluster wins.
    assert select_owner_cluster(clusters, file_indexes, [5.0, 5.0]) == 0


def test_owner_folder_enrolls_only_the_consistent_party(tmp_path, monkeypatch):
    repository = SpeakerRepository(tmp_path / "speakers.db")
    service = _build(tmp_path, repository=repository, diarizer=_MixedDiarizer())
    audio_a = _write(tmp_path / "ownerA" / "a.wav", b"a-bytes")
    audio_b = _write(tmp_path / "ownerA" / "b.wav", b"b-bytes")
    monkeypatch.setattr(
        service_module, "load_audio", lambda path: _mixed() if path == audio_a else _positive()
    )

    report = service.enroll_owner_recordings(
        "ownerA",
        [("ownerA/a.wav", audio_a), ("ownerA/b.wav", audio_b)],
        rebuild_index=False,
    )

    assert report.status == "ENROLLED"
    assert report.reference_count == 2
    assert report.owner_cluster_recordings == 2
    assert report.used_recordings == ["ownerA/a.wav", "ownerA/b.wav"]
    # The other party of the mixed call was detected and left out.
    assert [skip.persona_index for skip in report.skipped_personas] == [2]
    assert "owner cluster" in report.skipped_personas[0].reason
    references = repository.list_references("unit_test", "ownerA", active_only=False)
    assert {item.recording_id for item in references} == {"ownerA/a.wav", "ownerA/b.wav"}


def test_owner_folder_without_diarizer_enrolls_whole_recording(tmp_path, monkeypatch):
    service = _build(tmp_path)
    source = _write(tmp_path / "ownerA" / "a.wav")
    monkeypatch.setattr(service_module, "load_audio", lambda path: _positive())

    report = service.enroll_owner_recordings("ownerA", [("ownerA/a.wav", source)])

    assert report.status == "ENROLLED"
    assert report.reference_count == 1
    assert report.owner_cluster_recordings == 1
    assert report.skipped_personas == []


def test_owner_folder_records_the_owners_speech_segments(tmp_path, monkeypatch):
    """The owner's reference rows carry the speech ranges (seconds) each
    recording contributed, so the catalog's duplicate report can seek and play
    the original library file instead of the service copying it. Skipped
    other-party personas contribute no reference, so they record nothing."""
    repository = SpeakerRepository(tmp_path / "speakers.db")
    service = _build(
        tmp_path,
        repository=repository,
        diarizer=_MixedDiarizer(),
    )
    audio_a = _write(tmp_path / "ownerA" / "a.wav", b"a-bytes")
    audio_b = _write(tmp_path / "ownerA" / "b.wav", b"b-bytes")
    monkeypatch.setattr(
        service_module, "load_audio", lambda path: _mixed() if path == audio_a else _positive()
    )

    report = service.enroll_owner_recordings(
        "ownerA",
        [("ownerA/a.wav", audio_a), ("ownerA/b.wav", audio_b)],
        rebuild_index=False,
    )

    assert report.status == "ENROLLED"
    assert report.reference_count == 2
    references = repository.list_references("unit_test", "ownerA", active_only=False)
    assert len(references) == 2
    for reference in references:
        assert reference.speech_segments, "expected speech segments on the reference"
        start, end = reference.speech_segments[0]
        assert 0.0 <= start < end <= 8.0
    # No audio is copied anywhere.
    assert not service.audio_store.exists() or not any(service.audio_store.rglob("*.wav"))


def test_owner_folder_maps_cropped_segments_to_file_positions(tmp_path, monkeypatch):
    """A tail analysis window crops each recording's head; owner ranges stay file-relative.

    An 8 s recording cropped to its last 2 s starts 6 s into the file, so
    owner speech diarized across the whole cropped stream is file [6, 8) —
    playback seeks the original library file, so the crop offset must be
    folded into the recorded segments.
    """
    repository = SpeakerRepository(tmp_path / "speakers.db")
    service = EnrollmentService(
        config=_config(min_total=1.0, persona_minimum=1.0),
        preprocessor=AudioPreprocessor(
            AudioConfig(analysis_window_origin="tail", analysis_window_seconds=2.0)
        ),
        vad=_FullStreamVad(),
        embedder=_PolarityEmbedder(),
        repository=repository,
        search=MagicMock(),
        audio_store=tmp_path / "stored",
        diarizer=_MixedDiarizer(),
    )
    audio_a = _write(tmp_path / "ownerA" / "a.wav", b"a-bytes")
    audio_b = _write(tmp_path / "ownerA" / "b.wav", b"b-bytes")
    monkeypatch.setattr(service_module, "load_audio", lambda path: _positive())

    report = service.enroll_owner_recordings(
        "ownerA",
        [("ownerA/a.wav", audio_a), ("ownerA/b.wav", audio_b)],
        rebuild_index=False,
    )

    assert report.status == "ENROLLED"
    references = repository.list_references("unit_test", "ownerA", active_only=False)
    assert len(references) == 2
    for reference in references:
        assert reference.speech_segments == [[6.0, 8.0]]


def test_owner_folder_below_minimum_speech_is_skipped(tmp_path, monkeypatch):
    service = _build(
        tmp_path,
        config=_config(min_total=60.0),
        diarizer=_MixedDiarizer(),
    )
    source = _write(tmp_path / "ownerA" / "a.wav")
    monkeypatch.setattr(service_module, "load_audio", lambda path: _positive())

    report = service.enroll_owner_recordings("ownerA", [("ownerA/a.wav", source)])

    assert report.status == "SKIPPED"
    assert report.reference_count == 0
    assert any("minimum" in warning for warning in report.warnings)


def test_owner_batch_walks_first_level_folders_and_respects_selection(tmp_path, monkeypatch):
    root = tmp_path / "owners"
    _write(root / "ownerA" / "raw_wav_files" / "a.wav", b"a")
    _write(root / "ownerB" / "b.wav", b"b")
    service = _build(tmp_path)
    monkeypatch.setattr(service_module, "load_audio", lambda path: _positive())

    result = enroll_owner_batch(service, root, selected_owners={"ownerA"})

    assert result.total_speakers == 1
    assert result.enrolled_count == 1
    assert [item.speaker_id for item in result.items] == ["ownerA"]


def test_owner_batch_rejects_a_directory_without_owner_folders(tmp_path):
    root = tmp_path / "owners"
    root.mkdir()
    service = _build(tmp_path)

    with pytest.raises(EnrollmentValidationError, match="no owner subdirectories"):
        enroll_owner_batch(service, root)
