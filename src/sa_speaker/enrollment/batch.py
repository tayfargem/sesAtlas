import csv
import re
import threading
from collections import OrderedDict
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sa_core.exceptions import EnrollmentValidationError, SpeakerRecognitionError
from sa_speaker.types import (
    BatchEnrollmentItemResult,
    BatchEnrollmentResult,
    EnrollmentSourceContext,
)

from .run_recorder import EnrollmentRunRecorder
from .service import EnrollmentService

AUDIO_EXTENSIONS = {".aif", ".aiff", ".flac", ".m4a", ".mp3", ".ogg", ".opus", ".wav"}


@dataclass(slots=True)
class BatchEnrollmentEntry:
    speaker_id: str
    files: list[Path]
    display_name: str | None = None
    channel_indexes: list[int | None] = field(default_factory=list)
    recording_ids: list[str | None] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.channel_indexes:
            self.channel_indexes = [None] * len(self.files)
        if not self.recording_ids:
            self.recording_ids = [None] * len(self.files)


def _require_source(path: str | Path, kind: str) -> Path:
    source = Path(path).resolve()
    predicate = source.is_file if kind == "file" else source.is_dir
    if not predicate():
        raise EnrollmentValidationError(f"Batch enrollment {kind} does not exist: {source}")
    return source


def _parse_channel(channel_value: str, row_number: int) -> int:
    try:
        return int(channel_value)
    except ValueError as exc:
        raise EnrollmentValidationError(
            f"Batch enrollment CSV row {row_number} has invalid channel_index: {channel_value!r}"
        ) from exc


def entries_from_directory(
    root: str | Path,
    fixed_channel_index: int | None = None,
    speaker_pattern: re.Pattern[str] | None = None,
) -> list[BatchEnrollmentEntry]:
    source = _require_source(root, "directory")
    grouped: OrderedDict[str, BatchEnrollmentEntry] = OrderedDict()
    matched_directories = 0
    for directory in sorted(item for item in source.iterdir() if item.is_dir()):
        if speaker_pattern is None:
            speaker_id = directory.name
        else:
            match = speaker_pattern.match(directory.name)
            if match is None:
                continue
            if match.lastindex is None:
                raise EnrollmentValidationError(
                    f"speaker_pattern has no capture group (matched {directory.name!r}); "
                    "wrap the speaker id in (...)"
                )
            speaker_id = (match.group(1) or "").strip()
            if not speaker_id:
                continue
        matched_directories += 1
        files = sorted(
            path.resolve()
            for path in directory.rglob("*")
            if path.is_file() and path.suffix.lower() in AUDIO_EXTENSIONS
        )
        entry = grouped.setdefault(
            speaker_id,
            BatchEnrollmentEntry(speaker_id=speaker_id, files=[], display_name=speaker_id),
        )
        entry.files.extend(files)
        entry.channel_indexes.extend([fixed_channel_index] * len(files))
    for entry in grouped.values():
        entry.files = sorted(set(entry.files))
        if len(entry.channel_indexes) != len(entry.files):
            entry.channel_indexes = [None] * len(entry.files)
        if len(entry.recording_ids) != len(entry.files):
            entry.recording_ids = [None] * len(entry.files)
    if not matched_directories:
        raise EnrollmentValidationError(
            f"Batch enrollment directory has no speaker subdirectories: {source}"
        )
    return list(grouped.values())


def entries_from_manifest(
    manifest: str | Path, fixed_channel_index: int | None = None
) -> list[BatchEnrollmentEntry]:
    source = _require_source(manifest, "file")
    grouped: OrderedDict[str, BatchEnrollmentEntry] = OrderedDict()
    path_owners: dict[Path, str] = {}
    with source.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        fields = set(reader.fieldnames or [])
        missing_fields = {"speaker_id", "path"} - fields
        if missing_fields:
            raise EnrollmentValidationError(
                "Batch enrollment CSV is missing columns: " + ", ".join(sorted(missing_fields))
            )
        for row_number, row in enumerate(reader, start=2):
            speaker_id = (row.get("speaker_id") or "").strip()
            path_value = (row.get("path") or "").strip()
            display_name = (row.get("display_name") or "").strip() or None
            channel_value = (row.get("channel_index") or "").strip()
            channel_index = (
                _parse_channel(channel_value, row_number) if channel_value else fixed_channel_index
            )
            recording_id = (row.get("recording_id") or "").strip() or None
            if not speaker_id or not path_value:
                raise EnrollmentValidationError(
                    f"Batch enrollment CSV row {row_number} requires speaker_id and path"
                )
            audio_path = Path(path_value)
            if not audio_path.is_absolute():
                audio_path = source.parent / audio_path
            audio_path = audio_path.resolve()
            owner = path_owners.get(audio_path)
            if owner is not None and owner != speaker_id:
                raise EnrollmentValidationError(
                    f"Audio path is assigned to multiple speakers: {audio_path}"
                )
            path_owners[audio_path] = speaker_id
            entry = grouped.setdefault(
                speaker_id,
                BatchEnrollmentEntry(speaker_id=speaker_id, files=[], display_name=display_name),
            )
            if display_name and entry.display_name and display_name != entry.display_name:
                raise EnrollmentValidationError(
                    f"Conflicting display_name values for speaker '{speaker_id}'"
                )
            if display_name:
                entry.display_name = display_name
            if audio_path not in entry.files:
                entry.files.append(audio_path)
                entry.channel_indexes.append(channel_index)
                entry.recording_ids.append(recording_id)
    if not grouped:
        raise EnrollmentValidationError(f"Batch enrollment CSV is empty: {source}")
    return list(grouped.values())


def entries_from_external_mapping(
    recordings_manifest: str | Path,
    identity_mapping: str | Path,
) -> list[BatchEnrollmentEntry]:
    recordings_path = _require_source(recordings_manifest, "file")
    mapping_path = _require_source(identity_mapping, "file")
    recordings: dict[str, Path] = {}
    with recordings_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not {"recording_id", "path"}.issubset(set(reader.fieldnames or [])):
            raise EnrollmentValidationError("Recordings CSV requires recording_id and path columns")
        for row in reader:
            recording_id = (row.get("recording_id") or "").strip()
            path_value = (row.get("path") or "").strip()
            if not recording_id or not path_value:
                raise EnrollmentValidationError("Recordings CSV rows require recording_id and path")
            audio_path = Path(path_value)
            if not audio_path.is_absolute():
                audio_path = recordings_path.parent / audio_path
            recordings[recording_id] = audio_path.resolve()
    grouped: OrderedDict[str, BatchEnrollmentEntry] = OrderedDict()
    with mapping_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        required = {"recording_id", "channel_index", "speaker_id"}
        if not required.issubset(set(reader.fieldnames or [])):
            raise EnrollmentValidationError(
                "Identity mapping CSV requires recording_id, channel_index and speaker_id"
            )
        for row_number, row in enumerate(reader, start=2):
            recording_id = (row.get("recording_id") or "").strip()
            speaker_id = (row.get("speaker_id") or "").strip()
            if recording_id not in recordings or not speaker_id:
                raise EnrollmentValidationError(
                    f"Identity mapping references an unknown recording or speaker: {recording_id}"
                )
            display_name = (row.get("display_name") or "").strip() or None
            entry = grouped.setdefault(
                speaker_id,
                BatchEnrollmentEntry(speaker_id, [], display_name),
            )
            entry.files.append(recordings[recording_id])
            channel_value = (row.get("channel_index") or "").strip()
            entry.channel_indexes.append(_parse_channel(channel_value, row_number))
            entry.recording_ids.append(recording_id)
    if not grouped:
        raise EnrollmentValidationError("Identity mapping CSV is empty")
    return list(grouped.values())


def enroll_batch(
    service: EnrollmentService,
    entries: list[BatchEnrollmentEntry],
    source: str | Path,
    progress_cb: "Callable[[int, int, str], None] | None" = None,
    *,
    recorder: EnrollmentRunRecorder | None = None,
    source_context: EnrollmentSourceContext | None = None,
    run_settings: dict[str, Any] | None = None,
    source_kind: str = "unknown",
    max_workers: int | None = None,
) -> BatchEnrollmentResult:
    """Enroll every entry, optionally recording the run's provenance.

    ``recorder`` persists the run: the settings it used as resolved, each
    speaker's outcome, and the per-file skip reasons that otherwise die with the
    job. ``run_settings`` must be the configuration actually in force — the
    record filters folded through the effective audio config — not the
    configuration file's defaults, or the recorded settings would describe a run
    that never happened. ``source_context`` tells each reference which registered
    source its audio came from. None of the three changes what is enrolled.
    """
    items: list[BatchEnrollmentItemResult] = []
    total = len(entries)
    run_id = (
        recorder.begin(
            service,
            source_kind=source_kind,
            settings=run_settings or {},
            data_source_id=source_context.data_source_id if source_context else None,
            data_source_name=source_context.data_source_name if source_context else None,
        )
        if recorder is not None
        else None
    )
    workers = (
        max(1, int(max_workers))
        if max_workers is not None
        else max(1, int(getattr(getattr(service, "config", None), "workers", 1) or 1))
    )
    progress_lock = threading.Lock()
    completed = 0

    def _run_entry(entry: BatchEnrollmentEntry, is_new: bool) -> BatchEnrollmentItemResult:
        nonlocal completed
        with progress_lock:
            if progress_cb is not None:
                progress_cb(completed, total, entry.speaker_id)
        try:
            result = service.enroll(
                entry.speaker_id,
                entry.files,
                entry.display_name,
                channel_indexes=entry.channel_indexes,
                recording_ids=entry.recording_ids,
                rebuild_index=False,
                source_context=source_context,
            )
            item = BatchEnrollmentItemResult(
                speaker_id=entry.speaker_id,
                display_name=entry.display_name,
                status="ENROLLED",
                file_count=result.reference_count,
                speech_duration_seconds=result.speech_duration_seconds,
                warnings=result.warnings,
                is_new=is_new,
            )
            if recorder is not None and run_id is not None:
                recorder.record_speaker(
                    run_id,
                    entry.speaker_id,
                    status="ENROLLED",
                    is_new=is_new,
                    file_count=result.reference_count,
                    speech_duration_seconds=result.speech_duration_seconds,
                    display_name=entry.display_name,
                )
                recorder.record_warnings(run_id, entry.speaker_id, result.warnings)
            return item
        except SpeakerRecognitionError as exc:
            item = BatchEnrollmentItemResult(
                speaker_id=entry.speaker_id,
                display_name=entry.display_name,
                status="FAILED",
                file_count=len(entry.files),
                error=str(exc),
            )
            if recorder is not None and run_id is not None:
                recorder.record_speaker(
                    run_id,
                    entry.speaker_id,
                    status="FAILED",
                    is_new=False,
                    file_count=len(entry.files),
                    speech_duration_seconds=None,
                    display_name=entry.display_name,
                )
            return item
        finally:
            with progress_lock:
                completed += 1
                if progress_cb is not None:
                    progress_cb(completed, total, entry.speaker_id)

    if workers <= 1 or total <= 1:
        for entry in entries:
            # Asked before the enrollment, because a successful enroll always leaves
            # a profile behind and would then look like an update of an existing one.
            is_new = not service.has_profile(entry.speaker_id)
            items.append(_run_entry(entry, is_new))
    else:
        is_new_flags = [not service.has_profile(entry.speaker_id) for entry in entries]
        with ThreadPoolExecutor(max_workers=min(total, workers)) as executor:
            futures = [
                executor.submit(_run_entry, entry, is_new)
                for entry, is_new in zip(entries, is_new_flags, strict=True)
            ]
            items = [fut.result() for fut in futures]

    enrolled_count = sum(item.status == "ENROLLED" for item in items)
    failed_count = len(items) - enrolled_count
    status = "COMPLETED" if not failed_count else "FAILED" if not enrolled_count else "PARTIAL"
    if recorder is not None and run_id is not None:
        recorder.finish(
            run_id,
            total_speakers=len(items),
            enrolled_count=enrolled_count,
            failed_count=failed_count,
        )
    if enrolled_count and hasattr(service, "rebuild_search_index"):
        service.rebuild_search_index()
    return BatchEnrollmentResult(
        source=str(Path(source).resolve()),
        status=status,
        total_speakers=len(items),
        enrolled_count=enrolled_count,
        failed_count=failed_count,
        items=items,
        # A candidate record is an audio file, not a speaker: every entry carries
        # the files the run walked, including the ones a failed entry rejected.
        total_files=sum(len(entry.files) for entry in entries),
        new_count=sum(item.status == "ENROLLED" and item.is_new for item in items),
        existing_count=sum(item.status == "ENROLLED" and not item.is_new for item in items),
    )
