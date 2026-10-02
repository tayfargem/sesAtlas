import csv
import importlib
import json
from types import SimpleNamespace

import pytest

from sa_core.exceptions import EnrollmentValidationError
from sa_speaker.enrollment.batch import (
    BatchEnrollmentEntry,
    enroll_batch,
    entries_from_directory,
    entries_from_external_mapping,
    entries_from_manifest,
)
from sa_speaker.types import EnrollmentResult


def test_directory_input_uses_immediate_folder_name_as_speaker_id(tmp_path):
    first = tmp_path / "CUSTOMER_001"
    second = tmp_path / "CUSTOMER_002"
    (first / "session").mkdir(parents=True)
    second.mkdir()
    (first / "a.wav").write_bytes(b"audio")
    (first / "session" / "b.flac").write_bytes(b"audio")
    (second / "notes.txt").write_text("not audio", encoding="utf-8")

    entries = entries_from_directory(tmp_path)

    assert [entry.speaker_id for entry in entries] == ["CUSTOMER_001", "CUSTOMER_002"]
    assert [path.name for path in entries[0].files] == ["a.wav", "b.flac"]
    assert entries[1].files == []


def test_directory_input_merges_sessions_through_speaker_pattern(tmp_path):
    import re

    for name in ("aliperk-20150308-yyz", "aliperk-20150309-aab", "TR-x-20170211-ccr"):
        session = tmp_path / name
        (session / "wav").mkdir(parents=True)
        (session / "wav" / f"{name}.wav").write_bytes(b"audio")

    pattern = re.compile(r"^([^-]+)-\d{8}-[^-]+$")
    entries = entries_from_directory(tmp_path, speaker_pattern=pattern)

    assert [entry.speaker_id for entry in entries] == ["aliperk"]
    assert len(entries[0].files) == 2
    assert entries[0].display_name == "aliperk"


def test_csv_input_groups_relative_paths_and_optional_display_name(tmp_path):
    audio = tmp_path / "audio"
    audio.mkdir()
    first = audio / "a.wav"
    second = audio / "b.wav"
    first.write_bytes(b"a")
    second.write_bytes(b"b")
    manifest = tmp_path / "speakers.csv"
    with manifest.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["speaker_id", "path", "display_name"])
        writer.writeheader()
        writer.writerows(
            [
                {
                    "speaker_id": "CUSTOMER_001",
                    "path": "audio/a.wav",
                    "display_name": "Ayşe",
                },
                {
                    "speaker_id": "CUSTOMER_001",
                    "path": "audio/b.wav",
                    "display_name": "Ayşe",
                },
            ]
        )

    entries = entries_from_manifest(manifest)

    assert len(entries) == 1
    assert entries[0].speaker_id == "CUSTOMER_001"
    assert entries[0].display_name == "Ayşe"
    assert entries[0].files == [first.resolve(), second.resolve()]


def test_csv_rejects_one_audio_path_assigned_to_multiple_speakers(tmp_path):
    audio = tmp_path / "shared.wav"
    audio.write_bytes(b"audio")
    manifest = tmp_path / "speakers.csv"
    manifest.write_text(
        "speaker_id,path\nCUSTOMER_001,shared.wav\nCUSTOMER_002,shared.wav\n",
        encoding="utf-8",
    )

    with pytest.raises(EnrollmentValidationError, match="multiple speakers"):
        entries_from_manifest(manifest)


def test_batch_continues_after_expected_speaker_failure(tmp_path):
    class EnrollmentStub:
        def has_profile(self, speaker_id):
            return False

        def enroll(
            self,
            speaker_id,
            files,
            display_name,
            *,
            channel_indexes=None,
            recording_ids=None,
            rebuild_index=True,
            source_context=None,
        ):
            if speaker_id == "CUSTOMER_002":
                raise EnrollmentValidationError("not enough total speech")
            return EnrollmentResult(
                speaker_id=speaker_id,
                reference_count=len(files),
                speech_duration_seconds=25.0,
                embedding_model="test_model",
                dimension=2,
            )

    entries = [
        BatchEnrollmentEntry("CUSTOMER_001", [tmp_path / "a.wav"], "Ayşe"),
        BatchEnrollmentEntry("CUSTOMER_002", [tmp_path / "b.wav"], "Mehmet"),
    ]
    ticks: list[tuple[int, int, str]] = []

    result = enroll_batch(
        EnrollmentStub(),
        entries,
        tmp_path,
        progress_cb=lambda done, total, current: ticks.append((done, total, current)),
    )

    assert result.status == "PARTIAL"
    assert result.total_speakers == 2
    assert result.enrolled_count == 1
    assert result.failed_count == 1
    assert [item.status for item in result.items] == ["ENROLLED", "FAILED"]
    assert result.items[1].error == "not enough total speech"
    assert [(done, total) for done, total, _ in ticks] == [
        (0, 2),
        (1, 2),
        (1, 2),
        (2, 2),
    ]
    assert [current for _, _, current in ticks] == [
        "CUSTOMER_001",
        "CUSTOMER_001",
        "CUSTOMER_002",
        "CUSTOMER_002",
    ]


def test_batch_separates_new_speakers_from_catalog_updates(tmp_path):
    """The summary needs new-vs-existing, which only the pre-enroll state knows.

    A successful enroll always leaves a profile behind, so asking afterwards
    would report every speaker as an update. The batch therefore asks the
    service first, and counts the audio files rather than the speakers for the
    "candidate records" total.
    """
    asked: list[str] = []

    class EnrollmentStub:
        def has_profile(self, speaker_id):
            asked.append(speaker_id)
            return speaker_id == "CUSTOMER_002"

        def enroll(self, speaker_id, files, display_name, **kwargs):
            return EnrollmentResult(
                speaker_id=speaker_id,
                reference_count=len(files),
                speech_duration_seconds=25.0,
                embedding_model="test_model",
                dimension=2,
            )

    entries = [
        BatchEnrollmentEntry("CUSTOMER_001", [tmp_path / "a.wav", tmp_path / "b.wav"]),
        BatchEnrollmentEntry("CUSTOMER_002", [tmp_path / "c.wav"]),
    ]

    result = enroll_batch(EnrollmentStub(), entries, tmp_path)

    assert asked == ["CUSTOMER_001", "CUSTOMER_002"]
    assert [item.is_new for item in result.items] == [True, False]
    assert result.new_count == 1
    assert result.existing_count == 1
    assert result.total_files == 3


def test_batch_cli_writes_json_report(tmp_path, monkeypatch):
    cli_module = importlib.import_module("sa_app.cli.main")
    source = tmp_path / "speakers" / "CUSTOMER_001"
    source.mkdir(parents=True)
    (source / "reference.wav").write_bytes(b"audio")
    output = tmp_path / "batch-report.json"

    class EnrollmentStub:
        def has_profile(self, speaker_id):
            return False

        def enroll(
            self,
            speaker_id,
            files,
            display_name,
            *,
            channel_indexes=None,
            recording_ids=None,
            rebuild_index=True,
            source_context=None,
        ):
            return EnrollmentResult(
                speaker_id=speaker_id,
                reference_count=len(files),
                speech_duration_seconds=24.0,
                embedding_model="test_model",
                dimension=2,
            )

    runtime = SimpleNamespace(enrollment=EnrollmentStub(), close=lambda: None)
    monkeypatch.setattr(cli_module, "load_config", lambda _p, _o=None: object())
    monkeypatch.setattr(cli_module, "create_services", lambda _: runtime)

    exit_code = cli_module.main(
        [
            "--config",
            "unused.yaml",
            "enroll-batch",
            "--directory",
            str(tmp_path / "speakers"),
            "--output",
            str(output),
        ]
    )

    payload = json.loads(output.read_text(encoding="utf-8"))
    assert exit_code == 0
    assert payload["status"] == "COMPLETED"
    assert payload["enrolledCount"] == 1
    assert payload["items"][0]["speakerId"] == "CUSTOMER_001"


def test_directory_input_propagates_fixed_channel_index(tmp_path):
    first = tmp_path / "CUSTOMER_001"
    first.mkdir()
    (first / "a.wav").write_bytes(b"audio")
    (first / "b.wav").write_bytes(b"audio")

    entries = entries_from_directory(tmp_path, fixed_channel_index=1)

    assert entries[0].channel_indexes == [1, 1]


def test_speaker_pattern_requires_a_capture_group(tmp_path):
    import re

    session = tmp_path / "aliperk-20150308-yyz"
    session.mkdir()
    (session / "session.wav").write_bytes(b"audio")

    with pytest.raises(EnrollmentValidationError, match="capture group"):
        entries_from_directory(tmp_path, speaker_pattern=re.compile(r"^[^-]+-\d{8}-[^-]+$"))


def test_manifest_rejects_non_numeric_channel_index(tmp_path):
    audio = tmp_path / "a.wav"
    audio.write_bytes(b"audio")
    manifest = tmp_path / "speakers.csv"
    manifest.write_text(
        "speaker_id,path,channel_index\nCUSTOMER_001,a.wav,left\n",
        encoding="utf-8",
    )

    with pytest.raises(EnrollmentValidationError, match="invalid channel_index"):
        entries_from_manifest(manifest)


def test_external_mapping_rejects_non_numeric_channel_index(tmp_path):
    recordings = tmp_path / "recordings.csv"
    recordings.write_text("recording_id,path\nR1,a.wav\n", encoding="utf-8")
    mapping = tmp_path / "mapping.csv"
    mapping.write_text(
        "recording_id,channel_index,speaker_id\nR1,left,CUSTOMER_001\n",
        encoding="utf-8",
    )

    with pytest.raises(EnrollmentValidationError, match="invalid channel_index"):
        entries_from_external_mapping(recordings, mapping)


def test_batch_does_not_swallow_internal_type_errors(tmp_path):
    class BrokenStub:
        def has_profile(self, speaker_id):
            return False

        def enroll(self, speaker_id, files, display_name, **kwargs):
            raise TypeError("boom: internal API mismatch")

    entries = [BatchEnrollmentEntry("CUSTOMER_001", [tmp_path / "a.wav"], "Ayşe")]

    with pytest.raises(TypeError):
        enroll_batch(BrokenStub(), entries, tmp_path)
