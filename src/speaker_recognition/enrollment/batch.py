import csv
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path

from speaker_recognition.domain.models import (
    BatchEnrollmentItemResult,
    BatchEnrollmentResult,
)
from speaker_recognition.exceptions import EnrollmentValidationError, SpeakerRecognitionError

from .service import EnrollmentService

AUDIO_EXTENSIONS = {".aif", ".aiff", ".flac", ".m4a", ".mp3", ".ogg", ".opus", ".wav"}


@dataclass(slots=True)
class BatchEnrollmentEntry:
    speaker_id: str
    files: list[Path]
    display_name: str | None = None


def _require_source(path: str | Path, kind: str) -> Path:
    source = Path(path).resolve()
    predicate = source.is_file if kind == "file" else source.is_dir
    if not predicate():
        raise EnrollmentValidationError(f"Batch enrollment {kind} does not exist: {source}")
    return source


def entries_from_directory(root: str | Path) -> list[BatchEnrollmentEntry]:
    source = _require_source(root, "directory")
    speaker_directories = sorted(item for item in source.iterdir() if item.is_dir())
    if not speaker_directories:
        raise EnrollmentValidationError(
            f"Batch enrollment directory has no speaker subdirectories: {source}"
        )
    return [
        BatchEnrollmentEntry(
            speaker_id=directory.name,
            display_name=directory.name,
            files=sorted(
                path.resolve()
                for path in directory.rglob("*")
                if path.is_file() and path.suffix.lower() in AUDIO_EXTENSIONS
            ),
        )
        for directory in speaker_directories
    ]


def entries_from_manifest(manifest: str | Path) -> list[BatchEnrollmentEntry]:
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
    if not grouped:
        raise EnrollmentValidationError(f"Batch enrollment CSV is empty: {source}")
    return list(grouped.values())


def enroll_batch(
    service: EnrollmentService,
    entries: list[BatchEnrollmentEntry],
    source: str | Path,
) -> BatchEnrollmentResult:
    items: list[BatchEnrollmentItemResult] = []
    for entry in entries:
        try:
            result = service.enroll(entry.speaker_id, entry.files, entry.display_name)
            items.append(
                BatchEnrollmentItemResult(
                    speaker_id=entry.speaker_id,
                    display_name=entry.display_name,
                    status="ENROLLED",
                    file_count=result.reference_count,
                    speech_duration_seconds=result.speech_duration_seconds,
                )
            )
        except SpeakerRecognitionError as exc:
            items.append(
                BatchEnrollmentItemResult(
                    speaker_id=entry.speaker_id,
                    display_name=entry.display_name,
                    status="FAILED",
                    file_count=len(entry.files),
                    error=str(exc),
                )
            )
    enrolled_count = sum(item.status == "ENROLLED" for item in items)
    failed_count = len(items) - enrolled_count
    status = "COMPLETED" if not failed_count else "FAILED" if not enrolled_count else "PARTIAL"
    return BatchEnrollmentResult(
        source=str(Path(source).resolve()),
        status=status,
        total_speakers=len(items),
        enrolled_count=enrolled_count,
        failed_count=failed_count,
        items=items,
    )
