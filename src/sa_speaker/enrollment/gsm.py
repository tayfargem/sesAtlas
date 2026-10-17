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
import logging
import threading
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf

from sa_core.audio import AudioPreprocessor, load_audio
from sa_core.exceptions import (
    AudioSkippedError,
    EnrollmentValidationError,
    SpeakerRecognitionError,
)
from sa_core.types import AudioStream
from sa_core.vad.base import VoiceActivityDetector
from sa_speaker.types import (
    GsmFolderReport,
    GsmPhoneReport,
    GsmRecordingReport,
    RecordingEnrollmentResult,
)

from .batch import AUDIO_EXTENSIONS, BatchEnrollmentEntry
from .service import EnrollmentService

logger = logging.getLogger("sa_speaker.enrollment")

# Filename direction terms that select which stereo channel carries the customer.
GSM_CUSTOMER_TERM = "gelen"  # left (ch 0) = customer, right (ch 1) = call center
GSM_AGENT_TERM = "giden"  # right (ch 1) = customer, left (ch 0) = call center
GSM_UNKNOWN_TERM = "bilinmiyor"  # direction unknown -> skipped
_CHANNEL_STATUSES = ("VALID", "CROSSTALK", "MONO", "ERROR")


def _require_gsm_root(root: str | Path) -> Path:
    source = Path(root).resolve()
    if not source.is_dir():
        raise EnrollmentValidationError(f"GSM directory does not exist: {source}")
    return source


def _audio_files(directory: Path) -> list[Path]:
    """Every audio recording under one phone-number folder, however it is nested.

    A call-recording export commonly keeps its files one level down — a
    ``raw_wav_files``/``wav`` container under the phone number — so the walk is
    recursive. Only the phone folder's own subtree is searched, so a recording
    can never be attributed to the neighbouring number; the phone number is still
    the first level, and the container directory is transparent.
    """
    return sorted(
        path.resolve()
        for path in directory.rglob("*")
        if path.is_file() and path.suffix.lower() in AUDIO_EXTENSIONS
    )


def named_direction_channels(stem: str) -> tuple[int, int] | None:
    """Map a recording filename stem to ``(customer_ch, cc_ch)`` for stereo files.

    ``gelen`` puts the customer on the left (0) and the call center on the right
    (1); ``giden`` swaps them. Files without a direction term are ignored.
    """
    lowered = stem.lower()
    if GSM_CUSTOMER_TERM in lowered:
        return (0, 1)
    if GSM_AGENT_TERM in lowered:
        return (1, 0)
    return None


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
        audio = preprocessor.preprocess(load_audio(path), scope="enrollment")
    except AudioSkippedError as exc:
        return GsmRecordingReport(
            phone_number, path, 0.0, 0.0, 0.0, 0.0, None, exc.code, note=str(exc)
        )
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
    max_workers: int = 4,
) -> GsmFolderReport:
    """Analyze every stereo recording under each phone-number subdirectory.

    A recording is ``CROSSTALK`` when both channels are too correlated to belong
    to two different speakers, ``MONO`` when it has fewer than two channels, and
    ``ERROR`` when it cannot be loaded or preprocessed. ``TOO_SHORT`` /
    ``SMALL_FILE`` mark recordings skipped by the audio preprocessor's pre-flight
    rules. Every valid recording votes for the side with more speech activity as
    the customer; the majority across the folder fixes the role labels for both
    channels.
    """
    source = _require_gsm_root(root)
    phone_files: list[tuple[str, list[Path]]] = []
    all_pairs: list[tuple[str, Path]] = []
    for directory in sorted(item for item in source.iterdir() if item.is_dir()):
        files = _audio_files(directory)
        if not files:
            continue
        phone_files.append((directory.name, files))
        all_pairs.extend((directory.name, path) for path in files)
    if not phone_files:
        raise EnrollmentValidationError(
            f"GSM directory has no subdirectories containing audio files: {source}"
        )

    workers = max(1, int(max_workers))
    if workers > 1 and len(all_pairs) > 1:
        with ThreadPoolExecutor(max_workers=min(len(all_pairs), workers)) as executor:
            analyzed = list(
                executor.map(
                    lambda pair: _analyze_recording(
                        pair[0],
                        pair[1],
                        preprocessor=preprocessor,
                        vad=vad,
                        max_correlation=max_correlation,
                        min_energy=min_energy,
                    ),
                    all_pairs,
                )
            )
    else:
        analyzed = [
            _analyze_recording(
                phone_name,
                path,
                preprocessor=preprocessor,
                vad=vad,
                max_correlation=max_correlation,
                min_energy=min_energy,
            )
            for phone_name, path in all_pairs
        ]

    analyzed_iter = iter(analyzed)
    phones: list[GsmPhoneReport] = []
    for phone_name, files in phone_files:
        phone = GsmPhoneReport(phone_number=phone_name)
        for _ in files:
            recording = next(analyzed_iter)
            phone.recordings.append(recording)
            if recording.vote == "left":
                phone.left_customer_votes += 1
            elif recording.vote == "right":
                phone.right_customer_votes += 1
        phones.append(phone)
    return GsmFolderReport(root=source, phones=phones)


CSV_COLUMNS = (
    "phone_number",
    "file",
    "direction",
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
                is_channel = recording.status in _CHANNEL_STATUSES
                writer.writerow(
                    [
                        recording.phone_number,
                        recording.file_path.name,
                        "" if recording.direction is None else recording.direction,
                        f"{recording.left_energy:.6f}",
                        f"{recording.right_energy:.6f}",
                        f"{recording.left_speech_seconds:.3f}",
                        f"{recording.right_speech_seconds:.3f}",
                        "" if recording.correlation is None else f"{recording.correlation:.4f}",
                        recording.status,
                        recording.vote,
                        phone.assigned_left_role if is_channel else "",
                        phone.assigned_right_role if is_channel else "",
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
                        "direction": recording.direction,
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
    use_channel_sides: bool = False,
    extract_roles: list[str] | None = None,
    max_correlation: float = 0.95,
    min_energy: float = 1e-8,
    customer_label: str = "customer",
    cc_label: str = "cc",
    analysis_output: str | Path | None = None,
) -> list[BatchEnrollmentEntry]:
    """Build enrollment entries for a GSM phone-number folder.

    The default (``use_channel_sides=False``) mode groups each recording by the
    direction term in its filename: ``gelen`` puts the customer on the left
    channel (0) and the call center on the right (1), while ``giden`` swaps
    them. Every labeled stereo file contributes its customer channel to the
    ``{phone}_customer`` entry and its call-center channel to ``{phone}_cc``;
    only the roles listed in ``extract_roles`` (default ``["customer"]``) are
    returned, so the call-center side is enrolled only when explicitly
    requested. Files without a direction term (or mono) are skipped.

    When ``use_channel_sides=True``, the legacy stereo analysis runs instead:
    each valid recording's left/right channel becomes ``{phone}_left_{role}`` /
    ``{phone}_right_{role}`` after a folder-wide majority vote. Crosstalk
    recordings (both channels carry the same conversation, so there is no side to
    separate) are enrolled as ``{phone}_mono`` with no channel index, which lets
    the preprocessor merge them to mono. ``analysis_output`` writes the
    underlying report as CSV in either mode.
    """
    if use_channel_sides:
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

        def entry_for(speaker_id: str) -> BatchEnrollmentEntry:
            entry = grouped.get(speaker_id)
            if entry is None:
                entry = BatchEnrollmentEntry(
                    speaker_id=speaker_id,
                    files=[],
                    display_name=speaker_id,
                )
                grouped[speaker_id] = entry
            return entry

        for phone in report.phones:
            roles = {
                0: customer_label if phone.assigned_left_role == "customer" else cc_label,
                1: cc_label if phone.assigned_left_role == "customer" else customer_label,
            }
            for recording in phone.recordings:
                if recording.status == "VALID":
                    for channel_index, role in roles.items():
                        side = "left" if channel_index == 0 else "right"
                        entry = entry_for(f"{phone.phone_number}_{side}_{role}")
                        entry.files.append(recording.file_path)
                        entry.channel_indexes.append(channel_index)
                        entry.recording_ids.append(
                            f"{phone.phone_number}/{recording.file_path.name}"
                        )
                elif recording.is_crosstalk:
                    # Both channels carry the same conversation, so neither side is
                    # a speaker of its own. A None channel index leaves the merge
                    # to AudioPreprocessor.streams, which collapses correlated
                    # channels to one mono stream.
                    entry = entry_for(f"{phone.phone_number}_mono")
                    entry.files.append(recording.file_path)
                    entry.channel_indexes.append(None)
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

    if analysis_output is not None:
        write_gsm_csv_report(analyze_named_gsm_folder(root), analysis_output)
    return _named_entries(
        root,
        customer_label=customer_label,
        cc_label=cc_label,
        extract_roles=extract_roles,
    )


def _named_entries(
    root: str | Path,
    *,
    customer_label: str,
    cc_label: str,
    extract_roles: list[str] | None = None,
) -> list[BatchEnrollmentEntry]:
    """Build customer/cc entries from filename direction terms (default GSM mode)."""
    source = _require_gsm_root(root)
    extract = set(extract_roles) if extract_roles else {customer_label}
    grouped: dict[str, BatchEnrollmentEntry] = {}
    roles: dict[str, str] = {}
    for directory in sorted(item for item in source.iterdir() if item.is_dir()):
        for path in _audio_files(directory):
            channels = named_direction_channels(path.stem)
            if channels is None:
                continue
            try:
                info = sf.info(path)
            except (RuntimeError, OSError):
                continue
            if info.channels < 2:
                continue
            customer_ch, cc_ch = channels
            phone = directory.name
            for label, channel_index in ((customer_label, customer_ch), (cc_label, cc_ch)):
                speaker_id = f"{phone}_{label}"
                roles[speaker_id] = label
                entry = grouped.get(speaker_id)
                if entry is None:
                    entry = BatchEnrollmentEntry(
                        speaker_id=speaker_id,
                        files=[],
                        display_name=speaker_id,
                    )
                    grouped[speaker_id] = entry
                entry.files.append(path)
                entry.channel_indexes.append(channel_index)
                entry.recording_ids.append(f"{phone}/{path.name}")
    entries = [grouped[sid] for sid in grouped if roles[sid] in extract]
    if not entries:
        raise EnrollmentValidationError(
            f"GSM directory produced no enrollable named recordings: {source}"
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


def analyze_named_gsm_folder(root: str | Path) -> GsmFolderReport:
    """Categorize recordings by filename direction term without loading audio.

    Each file is checked for a ``gelen``/``giden`` term and for stereo content.
    Results use ``NAMED`` (enrollable), ``SKIPPED_UNKNOWN`` (no direction term),
    ``MONO_SKIP`` (labeled but mono) or ``ERROR`` (unreadable) statuses.
    """
    source = _require_gsm_root(root)
    phones: list[GsmPhoneReport] = []
    for directory in sorted(item for item in source.iterdir() if item.is_dir()):
        files = _audio_files(directory)
        if not files:
            continue
        phone = GsmPhoneReport(phone_number=directory.name)
        for path in files:
            channels = named_direction_channels(path.stem)
            if channels is None:
                phone.recordings.append(
                    GsmRecordingReport(
                        phone.phone_number,
                        path,
                        0.0,
                        0.0,
                        0.0,
                        0.0,
                        None,
                        "SKIPPED_UNKNOWN",
                        note="filename has no gelen/giden term",
                    )
                )
                continue
            direction = GSM_CUSTOMER_TERM if channels == (0, 1) else GSM_AGENT_TERM
            try:
                info = sf.info(path)
                stereo = info.channels >= 2
            except (RuntimeError, OSError) as exc:
                phone.recordings.append(
                    GsmRecordingReport(
                        phone.phone_number,
                        path,
                        0.0,
                        0.0,
                        0.0,
                        0.0,
                        None,
                        "ERROR",
                        note=str(exc),
                        direction=direction,
                    )
                )
                continue
            if not stereo:
                phone.recordings.append(
                    GsmRecordingReport(
                        phone.phone_number,
                        path,
                        0.0,
                        0.0,
                        0.0,
                        0.0,
                        None,
                        "MONO_SKIP",
                        note="labeled but mono; skipped",
                        direction=direction,
                    )
                )
                continue
            phone.recordings.append(
                GsmRecordingReport(
                    phone.phone_number,
                    path,
                    0.0,
                    0.0,
                    0.0,
                    0.0,
                    None,
                    "NAMED",
                    note=f"customer ch {channels[0]}, cc ch {channels[1]}",
                    direction=direction,
                )
            )
        phones.append(phone)
    if not phones:
        raise EnrollmentValidationError(
            f"GSM directory has no subdirectories containing audio files: {source}"
        )
    return GsmFolderReport(root=source, phones=phones)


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
    use_channel_sides: bool = False,
    extract_roles: list[str] | None = None,
    max_correlation: float = 0.95,
    min_energy: float = 1e-8,
) -> tuple[list[dict], list[str]]:
    """Summarize a GSM root as per-phone entries plus warnings for skipped folders.

    In the default (filename) mode, each phone dict reports ``gelenCount`` /
    ``gidenCount`` and the ``roles`` / ``extractedRoles`` that will be enrolled.
    In ``use_channel_sides`` mode it reports the majority-voted ``leftRole`` /
    ``rightRole``. ``warnings`` lists subfolders that produced no enrollable
    recordings or lost recordings to crosstalk/mono/error.
    """
    phones: list[dict[str, Any]] = []
    warnings: list[str] = []
    if use_channel_sides:
        report = analyze_gsm_folder(
            root,
            preprocessor=preprocessor,
            vad=vad,
            max_correlation=max_correlation,
            min_energy=min_energy,
        )
        for phone in report.phones:
            skipped: list[str] = []
            if phone.crosstalk_count:
                skipped.append(f"{phone.crosstalk_count} crosstalk")
            if phone.mono_count:
                skipped.append(f"{phone.mono_count} mono")
            if phone.skipped_count:
                skipped.append(f"{phone.skipped_count} kısa/küçük atlandı")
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
                    "skippedCount": phone.skipped_count,
                    "errorCount": phone.error_count,
                    "leftRole": phone.assigned_left_role,
                    "rightRole": phone.assigned_right_role,
                }
            )
        return phones, warnings

    report = analyze_named_gsm_folder(root)
    extract = set(extract_roles) if extract_roles else {"customer"}
    for phone in report.phones:
        gelen = sum(
            1 for r in phone.recordings if r.status == "NAMED" and r.direction == GSM_CUSTOMER_TERM
        )
        giden = sum(
            1 for r in phone.recordings if r.status == "NAMED" and r.direction == GSM_AGENT_TERM
        )
        named_total = gelen + giden
        skipped_recordings = [r for r in phone.recordings if r.status != "NAMED"]
        detail_parts: list[str] = []
        if any(r.status == "SKIPPED_UNKNOWN" for r in skipped_recordings):
            detail_parts.append("etiketsiz")
        if any(r.status == "MONO_SKIP" for r in skipped_recordings):
            detail_parts.append("mono")
        if any(r.status == "ERROR" for r in skipped_recordings):
            detail_parts.append("hatalı")
        detail = ", ".join(detail_parts)
        if named_total == 0:
            warnings.append(f"{phone.phone_number}: kayıt yapılamaz ({detail})")
        elif detail:
            warnings.append(f"{phone.phone_number}: {detail} dosya atlandı")
        roles_present: list[str] = []
        if gelen:
            roles_present.append("customer")
        if giden:
            roles_present.append("cc")
        phones.append(
            {
                "phone": phone.phone_number,
                "fileCount": len(phone.recordings),
                "validCount": named_total,
                "gelenCount": gelen,
                "gidenCount": giden,
                "roles": roles_present,
                "extractedRoles": [r for r in roles_present if r in extract],
                "leftRole": None,
                "rightRole": None,
                "crosstalkCount": 0,
                "monoCount": sum(1 for r in skipped_recordings if r.status == "MONO_SKIP"),
                "errorCount": sum(1 for r in skipped_recordings if r.status == "ERROR"),
            }
        )
    return phones, warnings


def register_gsm_recordings_split(
    root: str | Path,
    service: EnrollmentService,
    *,
    selected_phones: set[str] | None = None,
    rebuild_index: bool = True,
    progress_cb: "Callable[[int, int, str], None] | None" = None,
    max_workers: int | None = None,
) -> list[RecordingEnrollmentResult]:
    """Register every diarized speaker of each GSM recording via multi-speaker registration.

    Unlike the channel/naming modes — which split each recording by stereo side
    and enroll one speaker per phone-number folder — this mode feeds each raw
    recording to :meth:`EnrollmentService.enroll_recording`, so authorities
    come from diarization instead of channel geometry. Persona ids are derived
    deterministically per recording (``544111_s1``, ``544111_s2`` ...).
    ``selected_phones`` restricts the phone-number subdirectories to process.

    A recording the preprocessor rejects (too short, too small) or that holds no
    usable speech is reported as an empty, warning-only result and the run
    continues with the next file: one bad call must not abandon the batch.
    """
    source = _require_gsm_root(root)
    directories = sorted(item for item in source.iterdir() if item.is_dir())
    if selected_phones:
        directories = [item for item in directories if item.name in selected_phones]
    if not directories:
        raise EnrollmentValidationError("No phone numbers selected for split registration")
    # Pair every file with its phone-number folder: `_audio_files` walks nested
    # containers (`raw_wav_files/0001.wav`), so the immediate parent is not the
    # phone and must never enter the id — per-folder counters collide across
    # numbers, and a colliding recording_id merges two callers into one persona.
    recordings = [(item.name, path) for item in directories for path in _audio_files(item)]
    if not recordings:
        raise EnrollmentValidationError(f"GSM directory has no audio files: {source}")

    workers = (
        max(1, int(max_workers))
        if max_workers is not None
        else max(1, int(getattr(getattr(service, "config", None), "workers", 1) or 1))
    )
    total = len(recordings)
    progress_lock = threading.Lock()
    started = 0

    def _run_recording(phone: str, path: Path) -> RecordingEnrollmentResult:
        nonlocal started
        with progress_lock:
            idx = started
            started += 1
            if progress_cb is not None:
                progress_cb(idx, total, path.name)
        recording_id = f"{phone}_{path.stem}"
        try:
            return service.enroll_recording(recording_id, path, rebuild_index=False)
        except EnrollmentValidationError as exc:
            logger.warning(
                "gsm_split_skip recording=%s file=%s reason=%s",
                recording_id,
                path.name,
                exc,
            )
            return RecordingEnrollmentResult(
                recording_id=recording_id,
                source_path=str(path),
                detected_speaker_count=0,
                split_applied=False,
                personas=[],
                total_speech_seconds=0.0,
                warnings=[str(exc)],
            )

    if workers <= 1 or total <= 1:
        reports = [_run_recording(phone, path) for phone, path in recordings]
    else:
        with ThreadPoolExecutor(max_workers=min(total, workers)) as executor:
            futures = [executor.submit(_run_recording, phone, path) for phone, path in recordings]
            reports = [fut.result() for fut in futures]

    if rebuild_index and reports:
        service.rebuild_search_index()
    return reports
