"""Persistent local data-source registry and lightweight statistics."""

from __future__ import annotations

import json
import sqlite3
from builtins import list as list_type
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import soundfile as sf

AUDIO_SUFFIXES = {".wav", ".flac", ".ogg", ".mp3", ".m4a"}


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _audio_stats(root: Path) -> dict[str, Any]:
    files = [p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in AUDIO_SUFFIXES]
    duration = 0.0
    readable = 0
    speakers: set[str] = set()
    for path in files:
        try:
            info = sf.info(path)
            duration += float(info.duration)
            readable += 1
        except (RuntimeError, OSError):
            pass
        if path.parent != root:
            speakers.add(path.parent.name)
    return {
        "fileCount": len(files),
        "readableAudioFiles": readable,
        "speakerCount": len(speakers),
        "totalBytes": sum(p.stat().st_size for p in files),
        "totalDurationSeconds": duration,
    }


def _database_stats(path: Path) -> dict[str, Any]:
    result = {
        "fileCount": 1,
        "speakerCount": 0,
        "totalBytes": path.stat().st_size,
        "totalDurationSeconds": 0.0,
    }
    connection = sqlite3.connect(f"file:{path.resolve()}?mode=ro", uri=True)
    try:
        tables = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        if "speakers" in tables:
            result["speakerCount"] = int(
                connection.execute("SELECT COUNT(*) FROM speakers WHERE active=1").fetchone()[0]
            )
        if "enrollment_samples" in tables:
            result["totalDurationSeconds"] = float(
                connection.execute(
                    "SELECT COALESCE(SUM(speech_duration_seconds),0) FROM enrollment_samples"
                ).fetchone()[0]
            )
    finally:
        connection.close()
    return result


def inspect_source(path: Path, source_type: str) -> dict[str, Any]:
    resolved = path.expanduser().resolve()
    if source_type == "folder":
        if not resolved.is_dir():
            raise ValueError(f"Folder does not exist: {resolved}")
        stats = _audio_stats(resolved)
    elif source_type == "database":
        if not resolved.is_file():
            raise ValueError(f"Database does not exist: {resolved}")
        stats = _database_stats(resolved)
    else:
        raise ValueError("sourceType must be 'folder' or 'database'")
    return {"path": str(resolved), "sourceType": source_type, "stats": stats}


class DataSourceRegistry:
    def __init__(self, path: Path):
        self.path = path

    def list(self) -> list[dict[str, Any]]:
        if not self.path.is_file():
            return []
        try:
            value = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []
        return value if isinstance(value, list) else []

    def _write(self, sources: list_type[dict[str, Any]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        temporary.write_text(json.dumps(sources, indent=2, ensure_ascii=False), encoding="utf-8")
        temporary.replace(self.path)

    def add(self, name: str, path: Path, source_type: str) -> dict[str, Any]:
        inspected = inspect_source(path, source_type)
        sources = self.list()
        source = {
            "id": uuid4().hex,
            "name": name.strip() or Path(inspected["path"]).name,
            "enabled": True,
            "updatedAt": _now(),
            **inspected,
        }
        sources.append(source)
        self._write(sources)
        return source

    def update(self, source_id: str, *, enabled: bool | None = None, refresh: bool = False):
        sources = self.list()
        source = next((item for item in sources if item.get("id") == source_id), None)
        if source is None:
            raise KeyError(source_id)
        if enabled is not None:
            source["enabled"] = enabled
        if refresh:
            source.update(inspect_source(Path(source["path"]), source["sourceType"]))
        source["updatedAt"] = _now()
        self._write(sources)
        return source

    def delete(self, source_id: str) -> None:
        sources = self.list()
        remaining = [item for item in sources if item.get("id") != source_id]
        if len(remaining) == len(sources):
            raise KeyError(source_id)
        self._write(remaining)
