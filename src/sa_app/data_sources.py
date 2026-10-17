"""Persistent local data-source registry and lightweight statistics."""

from __future__ import annotations

import json
import logging
import re
import sqlite3
from builtins import list as list_type
from datetime import UTC, datetime
from pathlib import Path
from threading import RLock
from typing import Any
from uuid import uuid4

import numpy as np
import soundfile as sf
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from sa_app.audio_duration import DurationProbe
from sa_app.record_filters import RecordFilters
from sa_core.utils import utc_now_iso

AUDIO_SUFFIXES = {".aif", ".aiff", ".flac", ".m4a", ".mp3", ".ogg", ".opus", ".wav"}
REGISTRY_SCHEMA_VERSION = 1
FOLDER_LAYOUTS = ("flat", "gsm", "owner")
GSM_CORRELATION_LIMIT = 0.95
logger = logging.getLogger("sa_app.data_sources")


class DataSourceRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    path: str = Field(min_length=1)
    sourceType: str
    enabled: bool = True
    updatedAt: str
    stats: dict[str, Any]
    speakerIdPattern: str | None = None
    folderLayout: str | None = None
    recordFilters: RecordFilters | None = None


class DataSourceCatalog(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schemaVersion: int = REGISTRY_SCHEMA_VERSION
    sources: list[DataSourceRecord] = Field(default_factory=list)


def _now() -> str:
    """Alias for the shared clock so a registry row matches a catalog row."""
    return utc_now_iso()


def compile_speaker_pattern(pattern: str | None) -> re.Pattern[str] | None:
    """Compile an optional speaker-id extraction pattern (must contain a capture group)."""
    if pattern is None or not pattern.strip():
        return None
    try:
        compiled = re.compile(pattern)
    except re.error as exc:
        raise ValueError(f"Invalid speakerIdPattern: {exc}") from exc
    if compiled.groups < 1:
        raise ValueError("speakerIdPattern must contain a capture group for the speaker id")
    return compiled


def resolve_speaker_id(folder_name: str, pattern: re.Pattern[str] | None) -> str | None:
    """Extract the speaker id from a first-level folder name; None when it should be skipped."""
    if pattern is None:
        return folder_name
    match = pattern.match(folder_name)
    if match is None:
        return None
    speaker_id = (match.group(1) or "").strip()
    return speaker_id or None


def normalize_folder_layout(value: str | None) -> str | None:
    """Validate a requested folder layout; returns 'flat', 'gsm', 'owner' or None."""
    if value is None or not str(value).strip():
        return None
    cleaned = str(value).strip().lower()
    if cleaned == "auto":
        return "auto"
    if cleaned not in FOLDER_LAYOUTS:
        raise ValueError("folderLayout must be one of: flat, gsm, owner, auto")
    return cleaned


def _channels_distinct(path: Path, info: sf.SoundFileInfo, seconds: float = 2.0) -> bool:
    frames = min(int(info.frames), int(info.samplerate * seconds))
    data, _ = sf.read(path, start=0, stop=frames, dtype="float32", always_2d=True)
    if data.shape[0] < 2:
        return False
    left = data[:, 0]
    right = data[:, 1]
    if min(float(np.mean(left * left)), float(np.mean(right * right))) < 1e-8:
        return False
    with np.errstate(invalid="ignore", divide="ignore"):
        correlation = float(np.corrcoef(left, right)[0, 1])
    return bool(np.isfinite(correlation) and abs(correlation) < GSM_CORRELATION_LIMIT)


def detect_folder_layout(root: Path, sample_limit: int = 8) -> dict[str, Any]:
    """Recommend a folder layout ('flat' or 'gsm') from first-level subfolder content.

    Scans up to ``sample_limit`` subfolders, inspects the header of their first
    audio file and, for stereo files, the inter-channel correlation of a short
    leading chunk. A folder counts as GSM-like when its recordings are stereo
    with distinct channels. The GSM layout is recommended when at least 80% of
    the checkable subfolders are GSM-like.
    """
    resolved = root.expanduser().resolve()
    if not resolved.is_dir():
        raise ValueError(f"Folder does not exist: {resolved}")
    from sa_speaker.enrollment.gsm import (
        GSM_AGENT_TERM as _GSM_AGENT_TERM,
    )
    from sa_speaker.enrollment.gsm import (
        GSM_CUSTOMER_TERM as _GSM_CUSTOMER_TERM,
    )
    from sa_speaker.enrollment.gsm import (
        GSM_UNKNOWN_TERM as _GSM_UNKNOWN_TERM,
    )

    directories = sorted(item for item in resolved.iterdir() if item.is_dir())
    checked = gsm_like = numeric_named = named_like = 0
    examples: list[str] = []
    flat_examples: list[str] = []
    for directory in directories[:sample_limit]:
        audio = sorted(
            path
            for path in directory.iterdir()
            if path.is_file() and path.suffix.lower() in AUDIO_SUFFIXES
        )
        if not audio:
            continue
        try:
            info = sf.info(audio[0])
        except (RuntimeError, OSError):
            continue
        checked += 1
        is_stereo_distinct = info.channels >= 2 and _channels_distinct(audio[0], info)
        is_named = any(
            _GSM_CUSTOMER_TERM in path.stem.lower()
            or _GSM_AGENT_TERM in path.stem.lower()
            or _GSM_UNKNOWN_TERM in path.stem.lower()
            for path in audio
        )
        if is_stereo_distinct:
            gsm_like += 1
            if directory.name.isdigit():
                numeric_named += 1
        if is_named:
            named_like += 1
        if len(examples) < 3:
            examples.append(directory.name)
        if not is_stereo_distinct and not is_named and len(flat_examples) < 3:
            flat_examples.append(directory.name)
    if checked == 0:
        return {
            "layout": "flat",
            "checkedSubfolders": 0,
            "gsmLikeSubfolders": 0,
            "numericNamed": 0,
            "examples": [],
            "reason": (
                "Alt klasörlerde incelenebilir ses dosyası bulunamadı; düz yerleşim varsayıldı"
            ),
        }
    ratio = gsm_like / checked
    named_ratio = named_like / checked
    layout = "gsm" if (ratio >= 0.8 or named_ratio >= 0.8) else "flat"
    numeric_note = f" {numeric_named} tanesi numara adlı" if numeric_named else ""
    if layout == "gsm":
        if ratio >= 0.8:
            reason = (
                f"{checked} alt klasörün {gsm_like} tanesi farklı konuşmacılı stereo "
                f"kayıt içeriyor ({ratio:.0%});{numeric_note}"
            )
        else:
            reason = (
                f"{checked} alt klasörün {named_like} tanesi gelen/giden/bilinmiyor "
                f"etiketli kayıt içeriyor ({named_ratio:.0%}); GSM (isim etiketli) "
                f"yerleşimi önerildi{numeric_note}"
            )
    else:
        reason = (
            f"{checked} alt klasörden yalnız {gsm_like} tanesi stereo/farklı kanallı; "
            f"düz konuşmacı klasörleri gibi görünüyor"
        )
    preview_examples = examples if layout == "gsm" else flat_examples
    return {
        "layout": layout,
        "checkedSubfolders": checked,
        "gsmLikeSubfolders": gsm_like,
        "numericNamed": numeric_named,
        "examples": preview_examples,
        "reason": reason,
    }


def collect_speakers(
    root: Path,
    pattern: re.Pattern[str] | None,
    audio_suffixes: set[str] | None = None,
) -> tuple[dict[str, list[Path]], list[str]]:
    """Group audio files under ``root`` by extracted speaker id.

    Returns ``(groups, ignored_folders)`` where groups map speaker id to sorted audio
    paths and ignored folders are first-level directories that did not match.
    """
    suffixes = audio_suffixes or AUDIO_SUFFIXES
    resolved = root.expanduser().resolve()
    if not resolved.is_dir():
        raise ValueError(f"Folder does not exist: {resolved}")
    groups: dict[str, list[Path]] = {}
    ignored: list[str] = []
    for directory in sorted(item for item in resolved.iterdir() if item.is_dir()):
        speaker_id = resolve_speaker_id(directory.name, pattern)
        if speaker_id is None:
            ignored.append(directory.name)
            continue
        files = sorted(
            path.resolve()
            for path in directory.rglob("*")
            if path.is_file() and path.suffix.lower() in suffixes
        )
        if files:
            groups.setdefault(speaker_id, []).extend(files)
    return groups, ignored


def _audio_stats(
    root: Path,
    speaker_pattern: re.Pattern[str] | None = None,
    folder_layout: str | None = None,
) -> dict[str, Any]:
    candidates = [p for p in root.rglob("*") if p.is_file() and p.suffix.lower() in AUDIO_SUFFIXES]
    files: list[Path] = []
    for path in candidates:
        relative = path.relative_to(root)
        if (
            len(relative.parts) > 1
            and resolve_speaker_id(relative.parts[0], speaker_pattern) is None
        ):
            continue
        files.append(path)
    duration = 0.0
    readable = 0
    speakers: set[str] = set()
    phones: set[str] = set()
    for path in files:
        try:
            info = sf.info(path)
            duration += float(info.duration)
            readable += 1
        except (RuntimeError, OSError):
            pass
        relative = path.relative_to(root)
        if len(relative.parts) > 1:
            group = resolve_speaker_id(relative.parts[0], speaker_pattern) or ""
            speakers.add(group)
            phones.add(group if group else relative.parts[0])
    stats: dict[str, Any] = {
        "fileCount": len(files),
        "readableAudioFiles": readable,
        "speakerCount": len(speakers - {""}),
        "totalBytes": sum(p.stat().st_size for p in files),
        "totalDurationSeconds": duration,
    }
    if folder_layout == "gsm":
        # Light registration-time estimate: each phone-number folder holds two sides.
        # Precise valid/crosstalk counts require the VAD-based GSM inventory.
        phone_count = len(phones - {""})
        stats["phoneCount"] = phone_count
        stats["speakerCount"] = phone_count
    return stats


def _database_stats(path: Path) -> dict[str, Any]:
    result = {
        "fileCount": 1,
        "speakerCount": 0,
        "totalBytes": path.stat().st_size,
        "totalDurationSeconds": 0.0,
    }
    connection = sqlite3.connect(f"file:{path.resolve()}?mode=ro", uri=True, timeout=5.0)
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


def library_store_stats(root: Path) -> dict[str, Any]:
    """Cheap inventory stats for the enrollment reference store.

    Mirrors the folder stats shape (``fileCount``/``speakerCount``/``totalBytes``/
    ``totalDurationSeconds``) without probing audio headers, so the data-source
    listing stays fast for large stores; first-level folders count as speakers,
    matching :func:`_audio_stats`. ``totalDurationSeconds`` stays 0 because a
    real value would require a header probe of every recording.
    """
    resolved = root.expanduser()
    if not resolved.is_dir():
        return {
            "fileCount": 0,
            "speakerCount": 0,
            "totalBytes": 0,
            "totalDurationSeconds": 0.0,
        }
    files = [p for p in resolved.rglob("*") if p.is_file() and p.suffix.lower() in AUDIO_SUFFIXES]
    speakers = {
        p.relative_to(resolved).parts[0] for p in files if len(p.relative_to(resolved).parts) > 1
    }
    return {
        "fileCount": len(files),
        "speakerCount": len(speakers),
        "totalBytes": sum(p.stat().st_size for p in files),
        "totalDurationSeconds": 0.0,
    }


def inspect_source(
    path: Path,
    source_type: str,
    speaker_pattern: re.Pattern[str] | None = None,
    folder_layout: str | None = None,
) -> dict[str, Any]:
    resolved = path.expanduser().resolve()
    if source_type == "folder":
        if not resolved.is_dir():
            raise ValueError(f"Folder does not exist: {resolved}")
        stats = _audio_stats(resolved, speaker_pattern, folder_layout)
    elif source_type == "database":
        if not resolved.is_file():
            raise ValueError(f"Database does not exist: {resolved}")
        stats = _database_stats(resolved)
    else:
        raise ValueError("sourceType must be 'folder' or 'database'")
    return {"path": str(resolved), "sourceType": source_type, "stats": stats}


def folder_inventory(
    root: Path,
    speaker_pattern: re.Pattern[str] | None = None,
    *,
    probe: DurationProbe | None = None,
) -> list[dict[str, Any]]:
    """Return deterministic speaker/audio inventory using first-level folders as identities.

    When ``speaker_pattern`` is given, the identity is the pattern's first capture group
    and folders that do not match are excluded entirely.

    ``probe`` is optional because duration costs a header read per file: callers that
    only need paths (batch processing, execution-time resolution) pass nothing and get
    ``durationSeconds`` of ``None``. Pages that list records to an operator pass a probe
    so the list can show how much audio each identity holds.
    """
    resolved = root.resolve()
    if not resolved.is_dir():
        raise ValueError(f"Folder does not exist: {resolved}")
    grouped: dict[str, list[Path]] = {}
    for path in sorted(resolved.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in AUDIO_SUFFIXES:
            continue
        relative = path.relative_to(resolved)
        if len(relative.parts) <= 1:
            speaker_id = "unassigned"
        else:
            extracted = resolve_speaker_id(relative.parts[0], speaker_pattern)
            if extracted is None:
                continue
            speaker_id = extracted
        grouped.setdefault(speaker_id, []).append(path)
    inventory = [
        {
            "speakerId": speaker_id,
            "fileCount": len(files),
            "files": [str(path.relative_to(resolved)).replace("\\", "/") for path in files],
        }
        for speaker_id, files in sorted(grouped.items())
    ]
    if probe is not None:
        # Only present when probed, so a caller that never asked for durations keeps
        # the exact shape it had before.
        for item, (_, files) in zip(inventory, sorted(grouped.items()), strict=True):
            total, _unreadable = probe.total(files)
            item["durationSeconds"] = total
    return inventory


def database_inventory(path: Path) -> list[dict[str, Any]]:
    connection = sqlite3.connect(f"file:{path.resolve()}?mode=ro", uri=True, timeout=5.0)
    connection.row_factory = sqlite3.Row
    try:
        tables = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        if "speakers" not in tables:
            return []
        has_profiles = "speaker_profiles" in tables
        profile_join = "LEFT JOIN speaker_profiles p ON p.speaker_id=s.id" if has_profiles else ""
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


_REGISTRY_SCHEMA = """
CREATE TABLE IF NOT EXISTS data_sources (
    id TEXT PRIMARY KEY NOT NULL,
    name TEXT NOT NULL,
    path TEXT NOT NULL UNIQUE,
    source_type TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL,
    stats TEXT NOT NULL,
    speaker_id_pattern TEXT,
    folder_layout TEXT,
    record_filters TEXT
);
"""


def _is_sqlite(path: Path) -> bool:
    if not path.is_file():
        return False
    try:
        with path.open("rb") as handle:
            return handle.read(16) == b"SQLite format 3\x00"
    except OSError:
        return False


def _filters_column(source: dict[str, Any]) -> str | None:
    """Serialise a source's ``recordFilters`` for storage, or ``None`` when absent."""
    filters = source.get("recordFilters")
    return json.dumps(filters, ensure_ascii=False) if filters is not None else None


def _row_to_source(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "name": row["name"],
        "path": row["path"],
        "sourceType": row["source_type"],
        "enabled": bool(row["enabled"]),
        "updatedAt": row["updated_at"],
        "stats": json.loads(row["stats"]),
        "speakerIdPattern": row["speaker_id_pattern"],
        "folderLayout": row["folder_layout"],
        "recordFilters": (json.loads(row["record_filters"]) if row["record_filters"] else None),
    }


def _source_to_row(source: dict[str, Any]) -> tuple[Any, ...]:
    return (
        source["id"],
        source["name"],
        source["path"],
        source["sourceType"],
        int(bool(source.get("enabled", True))),
        source["updatedAt"],
        json.dumps(source.get("stats") or {}, ensure_ascii=False),
        source.get("speakerIdPattern"),
        source.get("folderLayout"),
        _filters_column(source),
    )


class DataSourceRegistry:
    def __init__(self, path: Path):
        self.path = path
        self._lock = RLock()
        self.warning: str | None = None
        self._connection: sqlite3.Connection | None = None
        path.parent.mkdir(parents=True, exist_ok=True)

    def _ensure_connection(self) -> sqlite3.Connection:
        if self._connection is not None:
            return self._connection
        with self._lock:
            if self._connection is not None:
                return self._connection
            path = self.path
            in_place_legacy = path.is_file() and not _is_sqlite(path)
            legacy_records = self._consume_legacy(path) if in_place_legacy else []
            connection = sqlite3.connect(path, check_same_thread=False)
            connection.row_factory = sqlite3.Row
            # WAL plus a busy timeout let several uvicorn workers share the
            # registry database; read-only requests never block the single writer.
            connection.execute("PRAGMA journal_mode = WAL")
            connection.execute("PRAGMA busy_timeout = 5000")
            connection.executescript(_REGISTRY_SCHEMA)
            # Databases created before the record-filter quick set get the
            # column added in place; PRAGMA table_info is the idempotent check.
            columns = {row[1] for row in connection.execute("PRAGMA table_info(data_sources)")}
            if "record_filters" not in columns:
                connection.execute("ALTER TABLE data_sources ADD COLUMN record_filters TEXT")
            for record in legacy_records:
                self._insert(connection, record)
            if not in_place_legacy and path.suffix != ".json":
                legacy = path.with_suffix(".json")
                if (
                    legacy.is_file()
                    and not _is_sqlite(legacy)
                    and self._entry_count(connection) == 0
                ):
                    for record in self._consume_legacy(legacy):
                        self._insert(connection, record)
            connection.commit()
            self._connection = connection
            return connection

    def _entry_count(self, connection: sqlite3.Connection) -> int:
        row = connection.execute("SELECT COUNT(*) AS count FROM data_sources").fetchone()
        return int(row["count"])

    def _insert(self, connection: sqlite3.Connection, source: dict[str, Any]) -> None:
        connection.execute(
            """INSERT INTO data_sources
               (id, name, path, source_type, enabled, updated_at, stats,
                speaker_id_pattern, folder_layout, record_filters)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            _source_to_row(source),
        )

    def _consume_legacy(self, legacy: Path) -> list[dict[str, Any]]:
        try:
            value = json.loads(legacy.read_text(encoding="utf-8"))
            if isinstance(value, list):
                value = {"schemaVersion": REGISTRY_SCHEMA_VERSION, "sources": value}
            catalog = DataSourceCatalog.model_validate(value)
            if catalog.schemaVersion != REGISTRY_SCHEMA_VERSION:
                raise ValueError(f"unsupported schemaVersion {catalog.schemaVersion}")
        except (OSError, json.JSONDecodeError, ValidationError, ValueError) as exc:
            self._quarantine(legacy, str(exc))
            return []
        records = [source.model_dump() for source in catalog.sources]
        renamed = legacy.with_name(legacy.name + ".migrated")
        try:
            legacy.replace(renamed)
        except OSError as exc:
            self.warning = f"Data-source registry migrated but could not archive {legacy}: {exc}"
            logger.error(self.warning)
        else:
            self.warning = None
        return records

    def _quarantine(self, path: Path, detail: str) -> None:
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
        backup = path.with_name(f"{path.name}.{stamp}.corrupt")
        try:
            path.replace(backup)
            self.warning = f"Invalid data-source registry moved to {backup}: {detail}"
        except OSError as exc:
            self.warning = f"Invalid data-source registry could not be quarantined: {exc}"
        logger.error(self.warning)

    def list(self) -> list[dict[str, Any]]:
        with self._lock:
            connection = self._ensure_connection()
            rows = connection.execute("SELECT * FROM data_sources").fetchall()
            return [_row_to_source(row) for row in rows]

    def get(self, source_id: str, *, enabled_only: bool = True) -> dict[str, Any]:
        source = next((item for item in self.list() if item.get("id") == source_id), None)
        if source is None or (enabled_only and not source.get("enabled", False)):
            raise KeyError(source_id)
        return source

    def inventory(
        self, source_id: str, *, probe: DurationProbe | None = None
    ) -> list_type[dict[str, Any]]:
        source = self.get(source_id)
        path = Path(source["path"])
        if source["sourceType"] == "folder":
            return folder_inventory(
                path, compile_speaker_pattern(source.get("speakerIdPattern")), probe=probe
            )
        return database_inventory(path)

    def speaker_pattern(self, source_id: str) -> re.Pattern[str] | None:
        return compile_speaker_pattern(self.get(source_id).get("speakerIdPattern"))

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

    def _duplicate(self, registered_path: Path, exclude: str | None) -> dict[str, Any] | None:
        for item in self.list():
            if (
                item.get("id") != exclude
                and Path(item.get("path", "")).resolve() == registered_path
            ):
                return item
        return None

    def add(
        self,
        name: str,
        path: Path,
        source_type: str,
        speaker_id_pattern: str | None = None,
        folder_layout: str | None = None,
    ) -> dict[str, Any]:
        compiled = compile_speaker_pattern(speaker_id_pattern)
        layout = normalize_folder_layout(folder_layout)
        if source_type == "folder":
            if layout == "auto":
                layout = detect_folder_layout(path)["layout"]
            elif layout is None:
                layout = "flat"
        else:
            layout = None
        inspected = inspect_source(path, source_type, compiled, layout if layout == "gsm" else None)
        with self._lock:
            connection = self._ensure_connection()
            if self._duplicate(Path(inspected["path"]), exclude=None) is not None:
                raise ValueError(f"Data source path is already registered: {inspected['path']}")
            source = {
                "id": uuid4().hex,
                "name": name.strip() or Path(inspected["path"]).name,
                "enabled": True,
                "updatedAt": _now(),
                "speakerIdPattern": speaker_id_pattern if compiled is not None else None,
                "folderLayout": layout,
                "recordFilters": None,
                **inspected,
            }
            try:
                with connection:
                    self._insert(connection, source)
            except sqlite3.IntegrityError:
                raise ValueError(
                    f"Data source path is already registered: {inspected['path']}"
                ) from None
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
        speaker_id_pattern: str | None = None,
        pattern_changed: bool = False,
        folder_layout: str | None = None,
    ):
        with self._lock:
            source = next((item for item in self.list() if item.get("id") == source_id), None)
            if source is None:
                raise KeyError(source_id)
            target_type = source_type or source["sourceType"]
            target_path = path if path is not None else Path(source["path"])
            if pattern_changed and not refresh:
                refresh = True
            requested_layout = normalize_folder_layout(folder_layout)
            if (
                folder_layout is not None
                and target_type == "folder"
                and requested_layout != normalize_folder_layout(source.get("folderLayout"))
                and not refresh
            ):
                refresh = True
            if refresh or path is not None or source_type is not None:
                resolved_layout = requested_layout
                if resolved_layout is None:
                    resolved_layout = normalize_folder_layout(source.get("folderLayout"))
                if target_type == "folder":
                    if resolved_layout is None or resolved_layout == "auto":
                        resolved_layout = str(detect_folder_layout(target_path)["layout"])
                else:
                    resolved_layout = None
                if pattern_changed:
                    compiled = compile_speaker_pattern(speaker_id_pattern)
                else:
                    compiled = compile_speaker_pattern(
                        speaker_id_pattern
                        if speaker_id_pattern is not None
                        else source.get("speakerIdPattern")
                    )
                inspected = inspect_source(
                    target_path,
                    target_type,
                    compiled,
                    resolved_layout if resolved_layout == "gsm" else None,
                )
                if self._duplicate(Path(inspected["path"]), exclude=source_id) is not None:
                    raise ValueError(f"Data source path is already registered: {inspected['path']}")
                source.update(inspected)
                source["folderLayout"] = resolved_layout
            if name is not None:
                cleaned_name = name.strip()
                if not cleaned_name:
                    raise ValueError("name cannot be empty")
                source["name"] = cleaned_name
            if enabled is not None:
                source["enabled"] = enabled
            if pattern_changed:
                source["speakerIdPattern"] = (speaker_id_pattern or "").strip() or None
            source["updatedAt"] = _now()
            connection = self._ensure_connection()
            try:
                with connection:
                    connection.execute(
                        """UPDATE data_sources SET
                           name = ?, path = ?, source_type = ?, enabled = ?, updated_at = ?,
                           stats = ?, speaker_id_pattern = ?, folder_layout = ?,
                           record_filters = ?
                           WHERE id = ?""",
                        (
                            source["name"],
                            source["path"],
                            source["sourceType"],
                            int(bool(source.get("enabled", True))),
                            source["updatedAt"],
                            json.dumps(source.get("stats") or {}, ensure_ascii=False),
                            source.get("speakerIdPattern"),
                            source.get("folderLayout"),
                            _filters_column(source),
                            source_id,
                        ),
                    )
            except sqlite3.IntegrityError:
                raise ValueError(
                    f"Data source path is already registered: {source['path']}"
                ) from None
            return source

    def delete(self, source_id: str) -> None:
        with self._lock:
            connection = self._ensure_connection()
            with connection:
                cursor = connection.execute("DELETE FROM data_sources WHERE id = ?", (source_id,))
            if cursor.rowcount == 0:
                raise KeyError(source_id)

    def set_record_filters(self, source_id: str, filters: RecordFilters | None) -> None:
        """Store (or clear) the enrollment record-filter quick set of a source.

        A ``None`` set clears any saved filters, so the source follows the
        global audio configuration again.
        """
        payload = filters.model_dump(mode="json") if filters is not None else None
        stored = json.dumps(payload, ensure_ascii=False) if payload is not None else None
        with self._lock:
            connection = self._ensure_connection()
            with connection:
                cursor = connection.execute(
                    "UPDATE data_sources SET record_filters = ?, updated_at = ? WHERE id = ?",
                    (stored, _now(), source_id),
                )
            if cursor.rowcount == 0:
                raise KeyError(source_id)
