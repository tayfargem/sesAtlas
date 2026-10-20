import csv
import importlib
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import numpy as np
import pytest
import soundfile as sf

from sa_core.audio.preprocessor import AudioPreprocessor
from sa_core.config.models import AudioConfig
from sa_core.exceptions import EnrollmentValidationError
from sa_core.types import (
    AudioStream,
    SpeechSegment,
)
from sa_core.vad import PassThroughVad
from sa_core.vad.base import VoiceActivityDetector
from sa_speaker.config import EnrollmentConfig
from sa_speaker.enrollment.gsm import (
    CSV_COLUMNS,
    analyze_gsm_folder,
    analyze_named_gsm_folder,
    entries_from_gsm_directory,
    filter_entries_by_phones,
    gsm_inventory,
    named_direction_channels,
    serialize_gsm_report,
    write_gsm_csv_report,
)
from sa_speaker.types import EnrollmentResult, RecordingEnrollmentResult

SAMPLE_RATE = 16000


class AmplitudeVad(VoiceActivityDetector):
    """Detects speech wherever |sample| reaches the threshold; per-channel via labels."""

    def __init__(self, threshold: float = 0.3) -> None:
        self.threshold = threshold

    def detect(self, stream: AudioStream) -> list[SpeechSegment]:
        mask = np.abs(stream.samples) >= self.threshold
        if not mask.any():
            return []
        indexes = np.flatnonzero(mask)
        return [
            SpeechSegment(
                float(indexes[0] / stream.sample_rate),
                float((indexes[-1] + 1) / stream.sample_rate),
            )
        ]


def write_call(
    path: Path,
    left_amplitude: float = 0.8,
    right_amplitude: float = 0.8,
    left_frequency: float = 190.0,
    right_frequency: float = 730.0,
    duration: float = 0.5,
) -> Path:
    time = np.arange(int(SAMPLE_RATE * duration), dtype=np.float32) / SAMPLE_RATE
    left = left_amplitude * np.sin(2 * np.pi * left_frequency * time)
    right = right_amplitude * np.sin(2 * np.pi * right_frequency * time)
    sf.write(path, np.column_stack((left, right)).astype(np.float32), SAMPLE_RATE)
    return path


def make_phone_folder(root: Path, phone: str, count: int = 1) -> Path:
    directory = root / phone
    directory.mkdir(parents=True, exist_ok=True)
    for index in range(count):
        write_call(directory / f"call_{index:02d}.wav")
    return directory


@pytest.fixture
def preprocessor() -> AudioPreprocessor:
    return AudioPreprocessor(AudioConfig(target_sample_rate=SAMPLE_RATE))


def test_distinct_channels_are_valid_and_default_to_left_customer(tmp_path, preprocessor):
    make_phone_folder(tmp_path, "05559112233")

    report = analyze_gsm_folder(tmp_path, preprocessor=preprocessor, vad=PassThroughVad())

    assert len(report.phones) == 1
    recording = report.phones[0].recordings[0]
    assert recording.status == "VALID"
    assert recording.correlation is not None and abs(recording.correlation) < 0.9
    assert recording.vote == "left"
    assert report.valid_recordings == 1


def test_identical_channels_flagged_as_crosstalk_and_merged_to_mono(tmp_path, preprocessor):
    directory = tmp_path / "05559112233"
    directory.mkdir()
    time = np.arange(SAMPLE_RATE // 2, dtype=np.float32) / SAMPLE_RATE
    tone = (0.4 * np.sin(2 * np.pi * 300.0 * time)).astype(np.float32)
    sf.write(directory / "call.wav", np.column_stack((tone, tone)), SAMPLE_RATE)

    report = analyze_gsm_folder(tmp_path, preprocessor=preprocessor, vad=PassThroughVad())

    recording = report.phones[0].recordings[0]
    assert recording.status == "CROSSTALK"
    assert recording.is_crosstalk
    assert "correlation" in (recording.note or "")
    # Correlated channels cannot be split into two speakers, so the recording is
    # not dropped: it enrolls as one mono-merged speaker of the phone folder.
    entries = entries_from_gsm_directory(
        tmp_path, preprocessor=preprocessor, vad=PassThroughVad(), use_channel_sides=True
    )

    assert [entry.speaker_id for entry in entries] == ["05559112233_mono"]
    assert entries[0].files == [(directory / "call.wav").resolve()]
    assert entries[0].channel_indexes == [None]


def test_crosstalk_recordings_join_the_mono_entry_of_their_phone_folder(tmp_path, preprocessor):
    directory = tmp_path / "05559112233"
    directory.mkdir()
    time = np.arange(SAMPLE_RATE // 2, dtype=np.float32) / SAMPLE_RATE
    tone = (0.4 * np.sin(2 * np.pi * 300.0 * time)).astype(np.float32)
    sf.write(directory / "a.wav", np.column_stack((tone, tone)), SAMPLE_RATE)
    sf.write(directory / "b.wav", np.column_stack((tone, tone)), SAMPLE_RATE)
    write_call(directory / "split.wav", left_amplitude=0.8, right_amplitude=0.02)

    entries = entries_from_gsm_directory(
        tmp_path, preprocessor=preprocessor, vad=PassThroughVad(), use_channel_sides=True
    )

    by_id = {entry.speaker_id: entry for entry in entries}
    assert by_id["05559112233_mono"].files == [
        (directory / "a.wav").resolve(),
        (directory / "b.wav").resolve(),
    ]
    assert by_id["05559112233_mono"].channel_indexes == [None, None]
    assert "05559112233_left_customer" in by_id
    assert by_id["05559112233_left_customer"].channel_indexes == [0]


def test_majority_vote_assigns_customer_role_per_folder(tmp_path, preprocessor):
    directory = tmp_path / "05559112233"
    directory.mkdir()
    write_call(directory / "a.wav", left_amplitude=0.8, right_amplitude=0.02)
    write_call(directory / "b.wav", left_amplitude=0.8, right_amplitude=0.02)
    write_call(directory / "c.wav", left_amplitude=0.02, right_amplitude=0.8)

    report = analyze_gsm_folder(
        tmp_path, preprocessor=preprocessor, vad=AmplitudeVad(threshold=0.3)
    )

    phone = report.phones[0]
    assert phone.left_customer_votes == 2
    assert phone.right_customer_votes == 1
    assert phone.assigned_left_role == "customer"
    assert phone.assigned_right_role == "cc"


def test_reversed_majority_flips_roles_in_speaker_ids(tmp_path, preprocessor):
    directory = tmp_path / "05559112233"
    directory.mkdir()
    write_call(directory / "a.wav", left_amplitude=0.8, right_amplitude=0.02)
    write_call(directory / "b.wav", left_amplitude=0.02, right_amplitude=0.8)
    write_call(directory / "c.wav", left_amplitude=0.02, right_amplitude=0.8)

    entries = entries_from_gsm_directory(
        tmp_path,
        preprocessor=preprocessor,
        vad=AmplitudeVad(threshold=0.3),
        use_channel_sides=True,
    )

    by_id = {entry.speaker_id: entry for entry in entries}
    assert set(by_id) == {"05559112233_left_cc", "05559112233_right_customer"}
    assert len(by_id["05559112233_left_cc"].files) == 3
    assert by_id["05559112233_left_cc"].channel_indexes == [0, 0, 0]
    assert by_id["05559112233_right_customer"].channel_indexes == [1, 1, 1]


def test_entries_group_files_with_channel_indexes_and_recording_ids(tmp_path, preprocessor):
    make_phone_folder(tmp_path, "05550001122", count=2)

    entries = entries_from_gsm_directory(
        tmp_path, preprocessor=preprocessor, vad=PassThroughVad(), use_channel_sides=True
    )

    assert [entry.speaker_id for entry in entries] == [
        "05550001122_left_customer",
        "05550001122_right_cc",
    ]
    left_entry = entries[0]
    assert left_entry.display_name == left_entry.speaker_id
    assert len(left_entry.files) == 2
    assert all(path.name.startswith("call_") for path in left_entry.files)
    assert left_entry.recording_ids == [f"05550001122/{path.name}" for path in left_entry.files]
    assert len(left_entry.recording_ids) == len(left_entry.channel_indexes)


def test_mono_and_error_files_reported_but_not_enrolled(tmp_path, preprocessor):
    directory = tmp_path / "05550001122"
    directory.mkdir()
    write_call(directory / "stereo.wav")
    time = np.arange(SAMPLE_RATE // 2, dtype=np.float32) / SAMPLE_RATE
    mono = (0.4 * np.sin(2 * np.pi * 250.0 * time)).astype(np.float32)
    sf.write(directory / "mono.wav", mono, SAMPLE_RATE)
    (directory / "broken.wav").write_bytes(b"not audio at all")

    report = analyze_gsm_folder(tmp_path, preprocessor=preprocessor, vad=AmplitudeVad())
    entries = entries_from_gsm_directory(
        tmp_path, preprocessor=preprocessor, vad=AmplitudeVad(), use_channel_sides=True
    )

    statuses = {item.file_path.name: item.status for item in report.phones[0].recordings}
    assert statuses == {"stereo.wav": "VALID", "mono.wav": "MONO", "broken.wav": "ERROR"}
    broken = next(
        item for item in report.phones[0].recordings if item.file_path.name == "broken.wav"
    )
    assert broken.note is not None
    assert all(len(entry.files) == 1 for entry in entries)


def test_empty_and_missing_roots_raise_validation_error(tmp_path, preprocessor):
    with pytest.raises(EnrollmentValidationError, match="does not exist"):
        analyze_gsm_folder(tmp_path / "missing", preprocessor=preprocessor, vad=PassThroughVad())
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(EnrollmentValidationError, match="no subdirectories"):
        analyze_gsm_folder(empty, preprocessor=preprocessor, vad=PassThroughVad())


def test_gsm_analysis_reports_too_short_as_skip(tmp_path):
    directory = tmp_path / "05550009988"
    directory.mkdir()
    write_call(directory / "short.wav", duration=0.2)
    strict = AudioPreprocessor(
        AudioConfig(target_sample_rate=SAMPLE_RATE, min_file_duration_seconds=0.5)
    )

    report = analyze_gsm_folder(tmp_path, preprocessor=strict, vad=PassThroughVad())

    statuses = {item.file_path.name: item.status for item in report.phones[0].recordings}
    assert statuses == {"short.wav": "TOO_SHORT"}
    assert report.phones[0].skipped_count == 1
    assert report.valid_recordings == 0


def test_csv_report_columns_rows_and_roles(tmp_path, preprocessor):
    directory = tmp_path / "05550001122"
    directory.mkdir()
    write_call(directory / "good.wav")
    write_call(
        directory / "echo.wav",
        left_frequency=300.0,
        right_frequency=300.0,
    )
    output = tmp_path / "reports" / "gsm.csv"

    report = analyze_gsm_folder(tmp_path, preprocessor=preprocessor, vad=PassThroughVad())
    written = write_gsm_csv_report(report, output)

    assert written == output.resolve()
    with output.open("r", encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert list(rows[0]) == list(CSV_COLUMNS)
    assert {row["status"] for row in rows} == {"VALID", "CROSSTALK"}
    assert rows[0]["left_role"] == "customer" and rows[0]["right_role"] == "cc"


def test_serialize_report_is_json_safe_with_totals(tmp_path, preprocessor):
    make_phone_folder(tmp_path, "05550001122")
    report = analyze_gsm_folder(tmp_path, preprocessor=preprocessor, vad=PassThroughVad())

    payload = serialize_gsm_report(report)

    assert payload["totals"] == {"phones": 1, "recordings": 1, "valid": 1, "crosstalk": 0}
    phone = payload["phones"][0]
    assert phone["assigned_left_role"] == "customer"
    assert phone["recordings"][0]["file_path"].endswith("call_00.wav")
    json.dumps(payload)


def test_analysis_output_sidecar_written_during_entry_building(tmp_path, preprocessor):
    make_phone_folder(tmp_path, "05550001122")
    sidecar = tmp_path / "analysis" / "gsm.csv"

    entries_from_gsm_directory(
        tmp_path,
        preprocessor=preprocessor,
        vad=PassThroughVad(),
        analysis_output=sidecar,
        use_channel_sides=True,
    )

    assert sidecar.is_file()


def test_filter_entries_by_phones_keeps_selected_prefixes(tmp_path, preprocessor):
    make_phone_folder(tmp_path, "05550001122")
    make_phone_folder(tmp_path, "05550003344")

    entries = entries_from_gsm_directory(
        tmp_path, preprocessor=preprocessor, vad=PassThroughVad(), use_channel_sides=True
    )

    selected = filter_entries_by_phones(entries, {"05550003344"})
    assert {entry.speaker_id.split("_", 1)[0] for entry in selected} == {"05550003344"}
    assert filter_entries_by_phones(entries, set()) == entries


def test_gsm_inventory_summarizes_phones_and_warns_on_skipped_folders(tmp_path, preprocessor):
    good = tmp_path / "05550001122"
    good.mkdir()
    write_call(good / "a.wav", left_amplitude=0.8, right_amplitude=0.02)
    bad = tmp_path / "05559998877"
    bad.mkdir()
    time = np.arange(SAMPLE_RATE // 2, dtype=np.float32) / SAMPLE_RATE
    tone = (0.4 * np.sin(2 * np.pi * 300.0 * time)).astype(np.float32)
    sf.write(bad / "call.wav", np.column_stack((tone, tone)), SAMPLE_RATE)

    phones, warnings = gsm_inventory(
        tmp_path, preprocessor=preprocessor, vad=AmplitudeVad(), use_channel_sides=True
    )

    by_phone = {item["phone"]: item for item in phones}
    assert by_phone["05550001122"]["validCount"] == 1
    assert by_phone["05550001122"]["leftRole"] == "customer"
    assert by_phone["05559998877"]["validCount"] == 0
    assert any("05559998877" in warning and "crosstalk" in warning for warning in warnings)


class _GsmEnrollmentStub:
    def __init__(self) -> None:
        self.preprocessor = AudioPreprocessor(AudioConfig(target_sample_rate=SAMPLE_RATE))
        self.vad = PassThroughVad()

    def has_profile(self, speaker_id: str) -> bool:
        return False

    def enroll(
        self,
        speaker_id: str,
        files: list[Path],
        display_name: str | None,
        *,
        channel_indexes=None,
        recording_ids=None,
        rebuild_index: bool = True,
        source_context=None,
    ) -> EnrollmentResult:
        return EnrollmentResult(
            speaker_id=speaker_id,
            reference_count=len(files),
            speech_duration_seconds=0.5 * len(files),
            embedding_model="test_model",
            dimension=8,
        )


def test_cli_analyze_gsm_writes_csv_report(tmp_path, monkeypatch):
    cli_module = importlib.import_module("sa_app.cli.main")
    gsm_root = tmp_path / "gsm"
    make_phone_folder(gsm_root, "05550001122")
    csv_output = tmp_path / "reports" / "gsm.csv"
    monkeypatch.setattr(
        cli_module,
        "load_config",
        lambda _p, _o=None: SimpleNamespace(  # noqa: E501
            enrollment=EnrollmentConfig()
        ),
    )
    monkeypatch.setattr(
        cli_module,
        "create_services",
        lambda _: SimpleNamespace(enrollment=_GsmEnrollmentStub(), close=lambda: None),
    )

    exit_code = cli_module.main(
        [
            "--config",
            "unused.yaml",
            "analyze-gsm",
            "--directory",
            str(gsm_root),
            "--output",
            str(csv_output),
            "--use-channel-sides",
        ]
    )

    assert exit_code == 0
    assert csv_output.is_file()
    rows = list(csv.DictReader(csv_output.open("r", encoding="utf-8", newline="")))
    assert rows and rows[0]["status"] == "VALID"


def test_cli_enroll_gsm_writes_json_report(tmp_path, monkeypatch):
    cli_module = importlib.import_module("sa_app.cli.main")
    gsm_root = tmp_path / "gsm"
    make_phone_folder(gsm_root, "05550001122", count=2)
    json_output = tmp_path / "reports" / "gsm-enrollment.json"
    monkeypatch.setattr(
        cli_module,
        "load_config",
        lambda _p, _o=None: SimpleNamespace(  # noqa: E501
            enrollment=EnrollmentConfig()
        ),
    )
    monkeypatch.setattr(
        cli_module,
        "create_services",
        lambda _: SimpleNamespace(enrollment=_GsmEnrollmentStub(), close=lambda: None),
    )

    exit_code = cli_module.main(
        [
            "--config",
            "unused.yaml",
            "enroll-gsm",
            "--directory",
            str(gsm_root),
            "--output",
            str(json_output),
            "--use-channel-sides",
        ]
    )

    payload = json.loads(json_output.read_text(encoding="utf-8"))
    assert exit_code == 0
    assert payload["status"] == "COMPLETED"
    assert payload["enrolledCount"] == 2
    assert {item["speakerId"] for item in payload["items"]} == {
        "05550001122_left_customer",
        "05550001122_right_cc",
    }


def _write_named_call(directory: Path, name: str) -> Path:
    return write_call(directory / name)


def test_named_direction_channels_maps_filename_term_to_channels():
    assert named_direction_channels("2026-01-01_10-00-00_gelen_1_1.wav") == (0, 1)
    assert named_direction_channels("2026-01-02_11-00-00_giden_2_2.wav") == (1, 0)
    assert named_direction_channels("2026-01-03_12-00-00_bilinmiyor_3_3.wav") is None
    assert named_direction_channels("plain_call.wav") is None


def test_gsm_walks_a_container_folder_under_the_phone_number(tmp_path, preprocessor):
    """A ``phone_number/raw_wav_files`` export must not read as an empty folder.

    The walk is recursive, so the container is transparent: the recordings are
    still attributed to the phone number, not to a speaker named after the
    container.
    """
    container = tmp_path / "05559112233" / "raw_wav_files"
    container.mkdir(parents=True)
    write_call(container / "call.wav")

    report = analyze_gsm_folder(tmp_path, preprocessor=preprocessor, vad=PassThroughVad())

    assert [phone.phone_number for phone in report.phones] == ["05559112233"]
    assert [item.file_path.name for item in report.phones[0].recordings] == ["call.wav"]
    assert report.valid_recordings == 1


def test_gsm_finds_recordings_at_several_depths_and_ignores_other_formats(tmp_path, preprocessor):
    phone = tmp_path / "05559112233"
    phone.mkdir()
    (phone / "raw_wav_files" / "deeper").mkdir(parents=True)
    write_call(phone / "top.wav")
    write_call(phone / "raw_wav_files" / "nested.wav")
    write_call(phone / "raw_wav_files" / "deeper" / "deep.wav")
    (phone / "notes.txt").write_text("not audio", encoding="utf-8")
    (phone / "raw_wav_files" / "cover.jpg").write_bytes(b"\xff\xd8\xff")

    report = analyze_gsm_folder(tmp_path, preprocessor=preprocessor, vad=PassThroughVad())

    assert report.total_recordings == 3
    assert {item.file_path.name for item in report.phones[0].recordings} == {
        "top.wav",
        "nested.wav",
        "deep.wav",
    }


def test_gsm_never_attributes_a_recording_to_a_neighbouring_phone(tmp_path, preprocessor):
    """Each phone folder is searched on its own, so nesting cannot cross over."""
    for phone in ("05559112233", "05559998877"):
        (tmp_path / phone / "raw_wav_files").mkdir(parents=True)
    write_call(tmp_path / "05559112233" / "raw_wav_files" / "mine.wav")
    write_call(tmp_path / "05559998877" / "raw_wav_files" / "theirs.wav")

    report = analyze_gsm_folder(tmp_path, preprocessor=preprocessor, vad=PassThroughVad())

    by_phone = {phone.phone_number: phone for phone in report.phones}
    assert set(by_phone) == {"05559112233", "05559998877"}
    assert [item.file_path.name for item in by_phone["05559112233"].recordings] == ["mine.wav"]
    assert [item.file_path.name for item in by_phone["05559998877"].recordings] == ["theirs.wav"]


def test_split_registration_reaches_recordings_inside_a_container_folder(tmp_path, monkeypatch):
    """The split mode reads the same helper, so a nested export is registered."""
    from sa_speaker.enrollment.gsm import register_gsm_recordings_split

    container = tmp_path / "gsm" / "05559112233" / "raw_wav_files"
    container.mkdir(parents=True)
    (container / "call.wav").write_bytes(b"audio")
    service = MagicMock()
    service.enroll_recording.return_value = RecordingEnrollmentResult(
        recording_id="05559112233_call",
        source_path=str(container / "call.wav"),
        detected_speaker_count=1,
        split_applied=False,
        personas=[],
        total_speech_seconds=1.0,
    )

    reports = register_gsm_recordings_split(tmp_path / "gsm", service)

    service.enroll_recording.assert_called_once()
    assert [report.recording_id for report in reports] == ["05559112233_call"]


def test_named_gsm_default_extracts_customer_from_gelen_and_giden(tmp_path, preprocessor):
    directory = tmp_path / "05550001122"
    directory.mkdir()
    _write_named_call(directory, "2026-01-01_10-00-00_gelen_1_1.wav")
    _write_named_call(directory, "2026-01-02_11-00-00_giden_2_2.wav")

    entries = entries_from_gsm_directory(tmp_path, preprocessor=preprocessor, vad=PassThroughVad())

    assert [entry.speaker_id for entry in entries] == ["05550001122_customer"]
    entry = entries[0]
    assert entry.recording_ids == [
        "05550001122/2026-01-01_10-00-00_gelen_1_1.wav",
        "05550001122/2026-01-02_11-00-00_giden_2_2.wav",
    ]
    # gelen -> left channel (0), giden -> right channel (1)
    assert entry.channel_indexes == [0, 1]


def test_named_gsm_extract_roles_includes_cc(tmp_path, preprocessor):
    directory = tmp_path / "05550001122"
    directory.mkdir()
    _write_named_call(directory, "a_gelen_x.wav")
    _write_named_call(directory, "b_giden_y.wav")

    entries = entries_from_gsm_directory(
        tmp_path,
        preprocessor=preprocessor,
        vad=PassThroughVad(),
        extract_roles=["customer", "cc"],
    )

    by_id = {entry.speaker_id: entry for entry in entries}
    assert set(by_id) == {"05550001122_customer", "05550001122_cc"}
    assert by_id["05550001122_customer"].channel_indexes == [0, 1]
    assert by_id["05550001122_cc"].channel_indexes == [1, 0]


def test_named_gsm_skips_unknown_and_unlabeled_files(tmp_path, preprocessor):
    directory = tmp_path / "05550001122"
    directory.mkdir()
    _write_named_call(directory, "2026-01-01_10-00-00_gelen_1_1.wav")
    _write_named_call(directory, "2026-01-02_11-00-00_bilinmiyor_2_2.wav")
    _write_named_call(directory, "plain_call.wav")

    entries = entries_from_gsm_directory(tmp_path, preprocessor=preprocessor, vad=PassThroughVad())

    assert [entry.speaker_id for entry in entries] == ["05550001122_customer"]
    assert len(entries[0].files) == 1


def test_named_gsm_skips_mono_labeled_file(tmp_path, preprocessor):
    directory = tmp_path / "05550001122"
    directory.mkdir()
    time = np.arange(SAMPLE_RATE // 2, dtype=np.float32) / SAMPLE_RATE
    tone = (0.4 * np.sin(2 * np.pi * 300.0 * time)).astype(np.float32)
    sf.write(directory / "2026-01-01_10-00-00_gelen_1_1.wav", tone, SAMPLE_RATE)  # mono
    _write_named_call(directory, "2026-01-02_11-00-00_gelen_2_2.wav")

    entries = entries_from_gsm_directory(tmp_path, preprocessor=preprocessor, vad=PassThroughVad())

    assert len(entries) == 1
    assert len(entries[0].files) == 1


def test_named_gsm_inventory_reports_directions_and_roles(tmp_path, preprocessor):
    directory = tmp_path / "05550001122"
    directory.mkdir()
    _write_named_call(directory, "a_gelen_x.wav")
    _write_named_call(directory, "b_giden_y.wav")
    _write_named_call(directory, "c_bilinmiyor_z.wav")

    phones, warnings = gsm_inventory(tmp_path, preprocessor=preprocessor, vad=PassThroughVad())

    phone = phones[0]
    assert phone["gelenCount"] == 1
    assert phone["gidenCount"] == 1
    assert phone["validCount"] == 2
    assert phone["roles"] == ["customer", "cc"]
    assert phone["extractedRoles"] == ["customer"]
    assert any("c_bilinmiyor" in warning or "etiketsiz" in warning for warning in warnings)


def test_named_gsm_analysis_report_marks_directions(tmp_path, preprocessor):
    directory = tmp_path / "05550001122"
    directory.mkdir()
    _write_named_call(directory, "a_gelen_x.wav")
    _write_named_call(directory, "b_giden_y.wav")

    report = analyze_named_gsm_folder(tmp_path)

    by_name = {rec.file_path.name: rec for phone in report.phones for rec in phone.recordings}
    assert by_name["a_gelen_x.wav"].status == "NAMED"
    assert by_name["a_gelen_x.wav"].direction == "gelen"
    assert by_name["b_giden_y.wav"].status == "NAMED"
    assert by_name["b_giden_y.wav"].direction == "giden"
