import sqlite3
from pathlib import Path

SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS speakers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    external_id TEXT NOT NULL UNIQUE,
    display_name TEXT,
    active INTEGER NOT NULL DEFAULT 1,
    speaker_type TEXT NOT NULL DEFAULT 'HUMAN',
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
    extraction_config TEXT,
    config_fingerprint TEXT,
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
    snr_db REAL NOT NULL DEFAULT 0,
    clipping_ratio REAL NOT NULL,
    quality_score REAL NOT NULL,
    active INTEGER NOT NULL DEFAULT 0,
    normalized INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    extraction_config TEXT,
    config_fingerprint TEXT,
    UNIQUE(speaker_id, model_key, audio_sha256, channel_index)
);
CREATE INDEX IF NOT EXISTS idx_speaker_references_model_active
ON speaker_references(model_key, active);
CREATE INDEX IF NOT EXISTS idx_speaker_references_speaker_model
ON speaker_references(speaker_id, model_key);
CREATE TABLE IF NOT EXISTS speaker_sub_centers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    profile_id INTEGER NOT NULL REFERENCES speaker_profiles(id) ON DELETE CASCADE,
    sub_index INTEGER NOT NULL,
    dimension INTEGER NOT NULL,
    embedding BLOB NOT NULL,
    embedding_sha256 TEXT NOT NULL,
    UNIQUE(profile_id, sub_index)
);
CREATE TABLE IF NOT EXISTS metadata (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
INSERT OR IGNORE INTO metadata(key, value) VALUES ('schema_version', '4');
INSERT OR IGNORE INTO metadata(key, value) VALUES ('catalog_revision', '0');
UPDATE metadata SET value='4' WHERE key='schema_version';
"""


class Database:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        self._connection = sqlite3.connect(path, check_same_thread=False)
        self._connection.row_factory = sqlite3.Row
        # The API serves reads from several threads and data-source inventory
        # opens a second read-only connection to the same file while writes are
        # running; WAL lets readers and the single writer proceed without
        # SQLITE_BUSY, and the busy timeout absorbs checkpoint contention.
        self._connection.execute("PRAGMA journal_mode = WAL")
        self._connection.execute("PRAGMA busy_timeout = 5000")
        self._connection.executescript(SCHEMA)
        self._migrate()
        self._connection.commit()

    def _migrate(self) -> None:
        """Apply safe schema migrations for existing databases."""
        cursor = self._connection.cursor()
        # Check if extraction_config column exists in speaker_references
        cursor.execute("PRAGMA table_info(speaker_references)")
        columns = {row[1] for row in cursor.fetchall()}
        if "extraction_config" not in columns:
            cursor.execute("ALTER TABLE speaker_references ADD COLUMN extraction_config TEXT")
            cursor.execute("ALTER TABLE speaker_references ADD COLUMN config_fingerprint TEXT")
        if "snr_db" not in columns:
            cursor.execute(
                "ALTER TABLE speaker_references ADD COLUMN snr_db REAL NOT NULL DEFAULT 0"
            )
        cursor.execute("PRAGMA table_info(speakers)")
        columns = {row[1] for row in cursor.fetchall()}
        if "speaker_type" not in columns:
            cursor.execute(
                "ALTER TABLE speakers ADD COLUMN speaker_type TEXT NOT NULL DEFAULT 'HUMAN'"
            )
        # Check if extraction_config column exists in speaker_profiles
        cursor.execute("PRAGMA table_info(speaker_profiles)")
        columns = {row[1] for row in cursor.fetchall()}
        if "extraction_config" not in columns:
            cursor.execute("ALTER TABLE speaker_profiles ADD COLUMN extraction_config TEXT")
            cursor.execute("ALTER TABLE speaker_profiles ADD COLUMN config_fingerprint TEXT")

    @property
    def connection(self) -> sqlite3.Connection:
        return self._connection

    def close(self) -> None:
        self._connection.close()
