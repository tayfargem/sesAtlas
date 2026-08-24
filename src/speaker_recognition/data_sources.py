"""Persistent local data-source registry and lightweight statistics."""

from __future__ import annotations

import json
import logging
import sqlite3
from builtins import list as list_type
from datetime import UTC, datetime
from pathlib import Path
from threading import RLock
from typing import Any
from uuid import uuid4

import soundfile as sf
from pydantic import BaseModel, ConfigDict, Field, ValidationError

AUDIO_SUFFIXES = {".wav", ".flac", ".ogg", ".mp3", ".m4a"}
REGISTRY_SCHEMA_VERSION = 1
logger = logging.getLogger("speaker_recognition.data_sources")


class DataSourceRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    path: str = Field(min_length=1)
    sourceType: str
    enabled: bool = True
    updatedAt: str
    stats: dict[str, Any]


class DataSourceCatalog(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schemaVersion: int = REGISTRY_SCHEMA_VERSION
    sources: list[DataSourceRecord] = Field(default_factory=list)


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
        relative = path.relative_to(root)
        if len(relative.parts) > 1:
            speakers.add(relative.parts[0])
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


def folder_inventory(root: Path) -> list[dict[str, Any]]:
    """Return deterministic speaker/audio inventory using first-level folders as identities."""
    resolved = root.resolve()
    if not resolved.is_dir():
        raise ValueError(f"Folder does not exist: {resolved}")
    grouped: dict[str, list[Path]] = {}
    for path in sorted(resolved.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in AUDIO_SUFFIXES:
            continue
        relative = path.relative_to(resolved)
        speaker_id = relative.parts[0] if len(relative.parts) > 1 else "unassigned"
        grouped.setdefault(speaker_id, []).append(path)
    return [
        {
            "speakerId": speaker_id,
            "fileCount": len(files),
            "files": [str(path.relative_to(resolved)).replace("\\", "/") for path in files],
        }
        for speaker_id, files in sorted(grouped.items())
    ]


def database_inventory(path: Path) -> list[dict[str, Any]]:
    connection = sqlite3.connect(f"file:{path.resolve()}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    try:
        tables = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        if "speakers" not in tables:
            return []
        has_profiles = "speaker_profiles" in tables
        profile_join = (
            "LEFT JOIN speaker_profiles p ON p.speaker_id=s.id" if has_profiles else ""
        )
        profile_count = "COUNT(p.id)" if has_profiles else "0"
        rows = connection.execute(
            f"""SELECT s.external_id, s.display_name, {profile_count} AS profile_count
                FROM speakers s {profile_join} WHERE s.active=1
                GROUP BY s.id ORDER BY s.external_id"""  # noqa: S608
        ).fetchall()
        return [
            {
                "speakerId": str(row["external_id"]),
                "displayName": row["display_name"],
                "profileCount": int(row["profile_count"]),
            }
            for row in rows
        ]
    finally:
        connection.close()


class DataSourceRegistry:
    def __init__(self, path: Path):
        self.path = path
        self._lock = RLock()
        self.warning: str | None = None

    def _quarantine(self, detail: str) -> None:
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
        backup = self.path.with_name(f"{self.path.name}.{stamp}.corrupt")
        try:
            self.path.replace(backup)
            self.warning = f"Invalid data-source registry moved to {backup}: {detail}"
        except OSError as exc:
            self.warning = f"Invalid data-source registry could not be quarantined: {exc}"
        logger.error(self.warning)

    def list(self) -> list[dict[str, Any]]:
        with self._lock:
            if not self.path.is_file():
                return []
            try:
                value = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(value, list):
                    value = {"schemaVersion": REGISTRY_SCHEMA_VERSION, "sources": value}
                catalog = DataSourceCatalog.model_validate(value)
                if catalog.schemaVersion != REGISTRY_SCHEMA_VERSION:
                    raise ValueError(
                        f"unsupported schemaVersion {catalog.schemaVersion}"
                    )
            except (OSError, json.JSONDecodeError, ValidationError, ValueError) as exc:
                self._quarantine(str(exc))
                return []
            self.warning = None
            return [source.model_dump() for source in catalog.sources]

    def _write(self, sources: list_type[dict[str, Any]]) -> None:
        catalog = DataSourceCatalog.model_validate(
            {"schemaVersion": REGISTRY_SCHEMA_VERSION, "sources": sources}
        )
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(self.path.suffix + ".tmp")
        temporary.write_text(
            json.dumps(catalog.model_dump(), indent=2, ensure_ascii=False), encoding="utf-8"
        )
        temporary.replace(self.path)
        self.warning = None

    def get(self, source_id: str, *, enabled_only: bool = True) -> dict[str, Any]:
        source = next((item for item in self.list() if item.get("id") == source_id), None)
        if source is None or (enabled_only and not source.get("enabled", False)):
            raise KeyError(source_id)
        return source

    def inventory(self, source_id: str) -> list_type[dict[str, Any]]:
        source = self.get(source_id)
        path = Path(source["path"])
        if source["sourceType"] == "folder":
            return folder_inventory(path)
        return database_inventory(path)

    def resolve_audio(self, source_id: str, relative_path: str) -> Path:
        source = self.get(source_id)
        if source["sourceType"] != "folder":
            raise ValueError("Audio files can only be selected from folder sources")
        root = Path(source["path"]).resolve()
        candidate = (root / relative_path).resolve()
        if root not in candidate.parents or not candidate.is_file():
            raise ValueError("Audio path is outside the selected data source or does not exist")
        if candidate.suffix.lower() not in AUDIO_SUFFIXES:
            raise ValueError("Selected file is not a supported audio file")
        return candidate

    def add(self, name: str, path: Path, source_type: str) -> dict[str, Any]:
        inspected = inspect_source(path, source_type)
        with self._lock:
            sources = self.list()
            duplicate = next(
                (
                    item
                    for item in sources
                    if Path(item.get("path", "")).resolve() == Path(inspected["path"])
                ),
                None,
            )
            if duplicate is not None:
                raise ValueError(f"Data source path is already registered: {inspected['path']}")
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

    def update(
        self,
        source_id: str,
        *,
        name: str | None = None,
        path: Path | None = None,
        source_type: str | None = None,
        enabled: bool | None = None,
        refresh: bool = False,
    ):
        with self._lock:
            sources = self.list()
            source = next((item for item in sources if item.get("id") == source_id), None)
            if source is None:
                raise KeyError(source_id)
            target_type = source_type or source["sourceType"]
            target_path = path if path is not None else Path(source["path"])
            if path is not None or source_type is not None or refresh:
                inspected = inspect_source(target_path, target_type)
                duplicate = next(
                    (
                        item
                        for item in sources
                        if item.get("id") != source_id
                        and Path(item.get("path", "")).resolve() == Path(inspected["path"])
                    ),
                    None,
                )
                if duplicate is not None:
                    raise ValueError(
                        f"Data source path is already registered: {inspected['path']}"
                    )
                source.update(inspected)
            if name is not None:
                cleaned_name = name.strip()
                if not cleaned_name:
                    raise ValueError("name cannot be empty")
                source["name"] = cleaned_name
            if enabled is not None:
                source["enabled"] = enabled
            source["updatedAt"] = _now()
            self._write(sources)
            return source

    def delete(self, source_id: str) -> None:
        with self._lock:
            sources = self.list()
            remaining = [item for item in sources if item.get("id") != source_id]
            if len(remaining) == len(sources):
                raise KeyError(source_id)
            self._write(remaining)
