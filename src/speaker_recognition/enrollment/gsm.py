"""GSM call-folder analysis and enrollment entry generation.

A GSM data root contains one subdirectory per phone number (e.g. ``05559112233``).
Each subdirectory holds stereo telephony recordings where channel 0 (left) is
typically the calling customer and channel 1 (right) the call-center agent.
This module verifies that both channels really carry distinct speakers, decides
per folder which side plays which role via majority voting, writes a CSV
categorization report, and produces :class:`BatchEnrollmentEntry` items that
enroll each side as its own speaker through the regular batch pipeline.
"""

import csv
from collections.abc import Sequence
from pathlib import Path

import numpy as np

from speaker_recognition.audio import AudioPreprocessor, load_audio
from speaker_recognition.domain.models import (
    AudioStream,
    GsmFolderReport,
    GsmPhoneReport,
    GsmRecordingReport,
)
from speaker_recognition.exceptions import EnrollmentValidationError, SpeakerRecognitionError
from speaker_recognition.vad.base import VoiceActivityDetector

from .batch import AUDIO_EXTENSIONS, BatchEnrollmentEntry


def _require_gsm_root(root: str | Path) -> Path:
    source = Path(root).resolve()
    if not source.is_dir():
        raise EnrollmentValidationError(f"GSM directory does not exist: {source}")
    return source


def _audio_files(directory: Path) -> list[Path]:
    return sorted(
        path.resolve()
        for path in directory.iterdir()
        if path.is_file() and path.suffix.lower() in AUDIO_EXTENSIONS
    )


def _speech_seconds(
    samples: np.ndarray, sample_rate: int, vad: VoiceActivityDetector, label: str
) -> float:
    stream = AudioStream(label, np.ascontiguousarray(samples, dtype=np.float32), sample_rate)
    try:
        segments = vad.detect(stream)
    except SpeakerRecognitionError:
        return 0.0
    return float(sum(segment.duration_seconds for segment in segments))


def _analyze_recording(
    phone_number: str,
    path: Path,
    *,
    preprocessor: AudioPreprocessor,
    vad: VoiceActivityDetector,
    max_correlation: float,
    min_energy: float,
) -> GsmRecordingReport:
    try:
        audio = preprocessor.preprocess(load_audio(path))
    except SpeakerRecognitionError as exc:
        return GsmRecordingReport(
            phone_number, path, 0.0, 0.0, 0.0, 0.0, None, "ERROR", note=str(exc)
        )
    if audio.channels < 2:
        return GsmRecordingReport(
            phone_number,
            path,
            0.0,
            0.0,
            0.0,
            0.0,
            None,
            "MONO",
            note=f"{audio.channels} channel(s); cannot attribute sides",
        )
    left = audio.samples[0]
    right = audio.samples[1]
    left_energy = float(np.mean(left * left))
    right_energy = float(np.mean(right * right))
    left_speech = _speech_seconds(left, audio.sample_rate, vad, "GSM_LEFT")
    right_speech = _speech_seconds(right, audio.sample_rate, vad, "GSM_RIGHT")
    correlation: float | None = None
    if min(left_energy, right_energy) >= min_energy:
        with np.errstate(invalid="ignore", divide="ignore"):
            value = float(np.corrcoef(left, right)[0, 1])
        if np.isfinite(value):
            correlation = value
    if correlation is not None and abs(correlation) >= max_correlation:
        return GsmRecordingReport(
            phone_number,
            path,
            left_energy,
            right_energy,
            left_speech,
            right_speech,
            correlation,
            "CROSSTALK",
            note=(
                f"inter-channel correlation {abs(correlation):.3f} "
                f">= limit {max_correlation:.3f}; channels are not distinct speakers"
            ),
        )
    vote = "left" if left_speech >= right_speech else "right"
    return GsmRecordingReport(
        phone_number,
        path,
        left_energy,
        right_energy,
        left_speech,
        right_speech,
        correlation,
        "VALID",
        vote=vote,
    )


def analyze_gsm_folder(
    root: str | Path,
    *,
    preprocessor: AudioPreprocessor,
    vad: VoiceActivityDetector,
    max_correlation: float = 0.95,
    min_energy: float = 1e-8,
) -> GsmFolderReport:
    """Analyze every stereo recording under each phone-number subdirectory.

    A recording is ``CROSSTALK`` when both channels are too correlated to belong
    to two different speakers, ``MONO`` when it has fewer than two channels, and
    ``ERROR`` when it cannot be loaded or preprocessed. Every valid recording
    votes for the side with more speech activity as the customer; the majority
    across the folder fixes the role labels for both channels.
    """
    source = _require_gsm_root(root)
    phones: list[GsmPhoneReport] = []
    for directory in sorted(item for item in source.iterdir() if item.is_dir()):
        files = _audio_files(directory)
        if not files:
            continue
        phone = GsmPhoneReport(phone_number=directory.name)
        for path in files:
            recording = _analyze_recording(
                directory.name,
                path,
                preprocessor=preprocessor,
                vad=vad,
                max_correlation=max_correlation,
                min_energy=min_energy,
            )
            phone.recordings.append(recording)
            if recording.vote == "left":
                phone.left_customer_votes += 1
            elif recording.vote == "right":
                phone.right_customer_votes += 1
        phones.append(phone)
    if not phones:
        raise EnrollmentValidationError(
            f"GSM directory has no subdirectories containing audio files: {source}"
        )
    return GsmFolderReport(root=source, phones=phones)


CSV_COLUMNS = (
    "phone_number",
    "file",
    "left_energy",
    "right_energy",
    "left_speech_seconds",
    "right_speech_seconds",
    "correlation",
    "status",
    "vote",
    "left_role",
    "right_role",
    "note",
)


def write_gsm_csv_report(report: GsmFolderReport, output: str | Path) -> Path:
    """Write the per-recording categorization to a simple CSV file."""
    destination = Path(output).resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(CSV_COLUMNS)
        for phone in report.phones:
            for recording in phone.recordings:
                writer.writerow(
                    [
                        recording.phone_number,
                        recording.file_path.name,
                        f"{recording.left_energy:.6f}",
                        f"{recording.right_energy:.6f}",
                        f"{recording.left_speech_seconds:.3f}",
                        f"{recording.right_speech_seconds:.3f}",
                        "" if recording.correlation is None else f"{recording.correlation:.4f}",
                        recording.status,
                        recording.vote,
                        phone.assigned_left_role,
                        phone.assigned_right_role,
                        recording.note or "",
                    ]
                )
    return destination


def serialize_gsm_report(report: GsmFolderReport) -> dict:
    """Return a JSON-safe plain-dict view of a report (snake_case keys)."""
    return {
        "root": str(report.root),
        "totals": {
            "phones": len(report.phones),
            "recordings": report.total_recordings,
            "valid": report.valid_recordings,
            "crosstalk": report.crosstalk_recordings,
        },
        "phones": [
            {
                "phone_number": phone.phone_number,
                "left_customer_votes": phone.left_customer_votes,
                "right_customer_votes": phone.right_customer_votes,
                "assigned_left_role": phone.assigned_left_role,
                "assigned_right_role": phone.assigned_right_role,
                "valid_count": phone.valid_count,
                "crosstalk_count": phone.crosstalk_count,
                "mono_count": phone.mono_count,
                "error_count": phone.error_count,
                "recordings": [
                    {
                        "file_path": str(recording.file_path),
                        "left_speech_seconds": round(recording.left_speech_seconds, 3),
                        "right_speech_seconds": round(recording.right_speech_seconds, 3),
                        "correlation": (
                            None
                            if recording.correlation is None
                            else round(recording.correlation, 4)
                        ),
                        "status": recording.status,
                        "vote": recording.vote,
                        "note": recording.note,
                    }
                    for recording in phone.recordings
                ],
            }
            for phone in report.phones
        ],
    }


def entries_from_gsm_directory(
    root: str | Path,
    *,
    preprocessor: AudioPreprocessor,
    vad: VoiceActivityDetector,
    max_correlation: float = 0.95,
    min_energy: float = 1e-8,
    customer_label: str = "customer",
    cc_label: str = "cc",
    analysis_output: str | Path | None = None,
) -> list[BatchEnrollmentEntry]:
    """Build one enrollment entry per surviving speaker side of every phone number.

    Crosstalk and unreadable recordings are excluded; mono files cannot be
    attributed to either side and are skipped as well. Each valid stereo file
    contributes its left channel to ``{phone}_left_{role}`` and its right channel
    to ``{phone}_right_{role}``, where ``role`` comes from the folder-wide
    majority vote. When ``analysis_output`` is given, the underlying report is
    also written there as CSV.
    """
    report = analyze_gsm_folder(
        root,
        preprocessor=preprocessor,
        vad=vad,
        max_correlation=max_correlation,
        min_energy=min_energy,
    )
    if analysis_output is not None:
        write_gsm_csv_report(report, analysis_output)
    grouped: dict[str, BatchEnrollmentEntry] = {}
    for phone in report.phones:
        roles = {
            0: customer_label if phone.assigned_left_role == "customer" else cc_label,
            1: cc_label if phone.assigned_left_role == "customer" else customer_label,
        }
        for recording in phone.recordings:
            if recording.status != "VALID":
                continue
            for channel_index, role in roles.items():
                side = "left" if channel_index == 0 else "right"
                speaker_id = f"{phone.phone_number}_{side}_{role}"
                entry = grouped.get(speaker_id)
                if entry is None:
                    entry = BatchEnrollmentEntry(
                        speaker_id=speaker_id,
                        files=[],
                        display_name=speaker_id,
                    )
                    grouped[speaker_id] = entry
                entry.files.append(recording.file_path)
                entry.channel_indexes.append(channel_index)
                entry.recording_ids.append(f"{phone.phone_number}/{recording.file_path.name}")
    entries = list(grouped.values())
    if not entries:
        raise EnrollmentValidationError(
            f"GSM directory produced no enrollable channel speakers: {report.root}"
        )
    for entry in entries:
        if len(entry.channel_indexes) != len(entry.files):
            raise EnrollmentValidationError(
                f"GSM entry '{entry.speaker_id}' has mismatched channel indexes and files"
            )
        if len(entry.recording_ids) != len(entry.files):
            raise EnrollmentValidationError(
                f"GSM entry '{entry.speaker_id}' has mismatched recording ids and files"
            )
    return entries


def gsm_analysis_options(config: object) -> dict[str, float | str]:
    """Extract GSM analysis kwargs from an ``EnrollmentConfig``-like object."""
    return {
        "max_correlation": getattr(config, "gsm_max_correlation", 0.95),
        "min_energy": getattr(config, "gsm_min_channel_energy", 1e-8),
        "customer_label": getattr(config, "gsm_customer_label", "customer"),
        "cc_label": getattr(config, "gsm_cc_label", "cc"),
    }


def filter_entries_by_phones(
    entries: Sequence[BatchEnrollmentEntry], selected: set[str]
) -> list[BatchEnrollmentEntry]:
    """Keep only entries whose phone-number prefix is in ``selected``."""
    if not selected:
        return list(entries)
    return [entry for entry in entries if entry.speaker_id.split("_", 1)[0] in selected]


def gsm_inventory(
    root: str | Path,
    *,
    preprocessor: AudioPreprocessor,
    vad: VoiceActivityDetector,
    max_correlation: float = 0.95,
    min_energy: float = 1e-8,
) -> tuple[list[dict], list[str]]:
    """Summarize a GSM root as per-phone entries plus warnings for skipped folders.

    Returns ``(phones, warnings)`` where each phone dict carries recording counts
    and the majority-voted channel roles, and ``warnings`` lists subfolders that
    produced no enrollable recordings or lost recordings to crosstalk/mono/error.
    """
    report = analyze_gsm_folder(
        root,
        preprocessor=preprocessor,
        vad=vad,
        max_correlation=max_correlation,
        min_energy=min_energy,
    )
    phones: list[dict] = []
    warnings: list[str] = []
    for phone in report.phones:
        skipped: list[str] = []
        if phone.crosstalk_count:
            skipped.append(f"{phone.crosstalk_count} crosstalk")
        if phone.mono_count:
            skipped.append(f"{phone.mono_count} mono")
        if phone.error_count:
            skipped.append(f"{phone.error_count} hatalı")
        detail = ", ".join(skipped)
        if not phone.valid_count:
            warnings.append(f"{phone.phone_number}: kayıt yapılamaz ({detail})")
        elif skipped:
            warnings.append(f"{phone.phone_number}: {detail} dosya atlandı")
        phones.append(
            {
                "phone": phone.phone_number,
                "fileCount": len(phone.recordings),
                "validCount": phone.valid_count,
                "crosstalkCount": phone.crosstalk_count,
                "monoCount": phone.mono_count,
                "errorCount": phone.error_count,
                "leftRole": phone.assigned_left_role,
                "rightRole": phone.assigned_right_role,
            }
        )
    return phones, warnings
