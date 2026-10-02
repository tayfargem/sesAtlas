import csv
import json
import re
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from typing import Any
from uuid import uuid4

from sa_app.config.assembly import ApplicationConfig

_RUN_ID_PATTERN = re.compile(r"\d{8}T\d{6}\d*Z-[0-9a-f]{8}")


def _dataset_scope(path: Path | None) -> dict[str, Any] | None:
    if path is None:
        return None
    resolved = path.resolve()
    payload = resolved.read_bytes()
    with resolved.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        rows = list(reader)
        columns = reader.fieldnames or []
    return {
        "path": str(resolved),
        "sha256": sha256(payload).hexdigest(),
        "bytes": len(payload),
        "rows": len(rows),
        "columns": columns,
    }


def _duration_seconds(report: dict[str, Any]) -> float:
    rows = report.get("models") or report.get("scales") or [report]
    return float(sum(float(row.get("wallClockSeconds", 0.0)) for row in rows))


def save_benchmark_run(
    report: dict[str, Any],
    config: ApplicationConfig,
    manifest: Path,
    *,
    kind: str = "single",
    enrollment_manifest: Path | None = None,
    scales: list[int] | None = None,
) -> dict[str, Any]:
    """Persist one complete, reproducible benchmark run as an atomic JSON record."""
    completed = datetime.now(UTC)
    duration = _duration_seconds(report)
    run_id = f"{completed.strftime('%Y%m%dT%H%M%S%fZ')}-{uuid4().hex[:8]}"
    record = {
        "schemaVersion": 1,
        "id": run_id,
        "kind": kind,
        "startedAt": (completed - timedelta(seconds=duration)).isoformat(),
        "completedAt": completed.isoformat(),
        "durationSeconds": duration,
        "scope": {
            "testDataset": _dataset_scope(manifest),
            "enrollmentDataset": _dataset_scope(enrollment_manifest),
            "scales": scales,
            "configuration": config.model_dump(mode="json"),
        },
        "report": report,
    }
    root = config.benchmark.history_directory
    root.mkdir(parents=True, exist_ok=True)
    destination = root / f"{run_id}.json"
    temporary = destination.with_suffix(".json.tmp")
    temporary.write_text(
        json.dumps(record, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    temporary.replace(destination)
    return record


def list_benchmark_runs(directory: Path, limit: int = 100) -> list[dict[str, Any]]:
    if not directory.is_dir():
        return []
    records: list[dict[str, Any]] = []
    for path in sorted(directory.glob("*.json"), reverse=True):
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(value, dict) and "report" in value:
            records.append(value)
        if len(records) >= limit:
            break
    return records


def list_deleted_benchmark_runs(directory: Path, limit: int = 100) -> list[dict[str, Any]]:
    """The trash directory, newest first, so the UI can offer restores."""
    trash = directory / "trash"
    if not trash.is_dir():
        return []
    records: list[dict[str, Any]] = []
    for path in sorted(trash.glob("*.json"), reverse=True):
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(value, dict) and "report" in value:
            records.append(value)
        if len(records) >= limit:
            break
    return records


def load_benchmark_run(directory: Path, run_id: str) -> dict[str, Any] | None:
    if not _RUN_ID_PATTERN.fullmatch(run_id):
        return None
    path = directory / f"{run_id}.json"
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return value if isinstance(value, dict) and "report" in value else None


def delete_benchmark_run(directory: Path, run_id: str) -> bool:
    """Move one run record into ``<directory>/trash`` so it disappears from listings.

    Returns True when the record existed and was moved, False otherwise.
    """
    if not _RUN_ID_PATTERN.fullmatch(run_id):
        return False
    path = directory / f"{run_id}.json"
    if not path.is_file():
        return False
    trash = directory / "trash"
    trash.mkdir(parents=True, exist_ok=True)
    path.replace(trash / path.name)
    return True


def restore_benchmark_run(directory: Path, run_id: str) -> bool:
    """Move a previously deleted record back from ``trash`` into active history."""
    if not _RUN_ID_PATTERN.fullmatch(run_id):
        return False
    source = directory / "trash" / f"{run_id}.json"
    if not source.is_file():
        return False
    source.replace(directory / f"{run_id}.json")
    return True
