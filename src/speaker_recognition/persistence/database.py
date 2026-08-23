import sqlite3
from pathlib import Path

SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS speakers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    external_id TEXT NOT NULL UNIQUE,
    display_name TEXT,
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS speaker_profiles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    speaker_id INTEGER NOT NULL REFERENCES speakers(id),
    model_key TEXT NOT NULL,
    dimension INTEGER NOT NULL,
    embedding BLOB NOT NULL,
    embedding_sha256 TEXT NOT NULL,
    reference_count INTEGER NOT NULL,
    normalized INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(speaker_id, model_key)
);
CREATE TABLE IF NOT EXISTS enrollment_samples (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    profile_id INTEGER NOT NULL REFERENCES speaker_profiles(id) ON DELETE CASCADE,
    source_name TEXT NOT NULL,
    audio_sha256 TEXT,
    speech_duration_seconds REAL NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS speaker_references (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    speaker_id INTEGER NOT NULL REFERENCES speakers(id) ON DELETE CASCADE,
    model_key TEXT NOT NULL,
    dimension INTEGER NOT NULL,
    embedding BLOB NOT NULL,
    embedding_sha256 TEXT NOT NULL,
    audio_sha256 TEXT NOT NULL,
    source_name TEXT NOT NULL,
    recording_id TEXT,
    channel_index INTEGER NOT NULL DEFAULT 0,
    speech_duration_seconds REAL NOT NULL,
    vad_activity_ratio REAL NOT NULL,
    clipping_ratio REAL NOT NULL,
    quality_score REAL NOT NULL,
    active INTEGER NOT NULL DEFAULT 0,
    normalized INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(speaker_id, model_key, audio_sha256, channel_index)
);
CREATE INDEX IF NOT EXISTS idx_speaker_references_model_active
ON speaker_references(model_key, active);
CREATE INDEX IF NOT EXISTS idx_speaker_references_speaker_model
ON speaker_references(speaker_id, model_key);
CREATE TABLE IF NOT EXISTS metadata (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
INSERT OR IGNORE INTO metadata(key, value) VALUES ('schema_version', '2');
INSERT OR IGNORE INTO metadata(key, value) VALUES ('catalog_revision', '0');
UPDATE metadata SET value='2' WHERE key='schema_version';
"""


class Database:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        self._connection = sqlite3.connect(path, check_same_thread=False)
        self._connection.row_factory = sqlite3.Row
        self._connection.executescript(SCHEMA)
        self._connection.commit()

    @property
    def connection(self) -> sqlite3.Connection:
        return self._connection

    def close(self) -> None:
        self._connection.close()
