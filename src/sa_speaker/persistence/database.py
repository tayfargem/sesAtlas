import sqlite3
from pathlib import Path

from sa_core.exceptions import DatabaseCorruptionError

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
    speech_segments TEXT,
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
    source_relative_path TEXT,
    data_source_id TEXT,
    data_source_name TEXT,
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
-- One row per enrollment run, so a speaker's detail page can report the settings
-- the run actually used. The settings are the *resolved* configuration (record
-- filters folded in), not the configuration file's defaults.
CREATE TABLE IF NOT EXISTS enrollment_runs (
    id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    source_kind TEXT NOT NULL,
    data_source_id TEXT,
    data_source_name TEXT,
    settings TEXT NOT NULL,
    model_key TEXT NOT NULL,
    total_speakers INTEGER NOT NULL DEFAULT 0,
    enrolled_count INTEGER NOT NULL DEFAULT 0,
    failed_count INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS enrollment_run_speakers (
    run_id TEXT NOT NULL REFERENCES enrollment_runs(id) ON DELETE CASCADE,
    speaker_id TEXT NOT NULL,
    status TEXT NOT NULL,
    is_new INTEGER NOT NULL DEFAULT 0,
    file_count INTEGER NOT NULL DEFAULT 0,
    speech_duration_seconds REAL,
    display_name TEXT,
    created_at TEXT NOT NULL,
    UNIQUE(run_id, speaker_id)
);
CREATE INDEX IF NOT EXISTS idx_enrollment_run_speakers_speaker
ON enrollment_run_speakers(speaker_id);
-- The skip reasons enrollment already produced, kept after the job that produced
-- them is gone. `reason` is the warning text verbatim and is only ever rendered.
CREATE TABLE IF NOT EXISTS speaker_run_warnings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL REFERENCES enrollment_runs(id) ON DELETE CASCADE,
    speaker_id TEXT NOT NULL,
    source_name TEXT NOT NULL,
    reason TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_speaker_run_warnings_speaker
ON speaker_run_warnings(speaker_id);
CREATE TABLE IF NOT EXISTS metadata (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
INSERT OR IGNORE INTO metadata(key, value) VALUES ('schema_version', '5');
INSERT OR IGNORE INTO metadata(key, value) VALUES ('catalog_revision', '0');
UPDATE metadata SET value='5' WHERE key='schema_version';
"""


class Database:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(path, check_same_thread=False)
        self._connection = connection
        try:
            connection.row_factory = sqlite3.Row
            # The API serves reads from several threads and data-source inventory
            # opens a second read-only connection to the same file while writes are
            # running; WAL lets readers and the single writer proceed without
            # SQLITE_BUSY, and the busy timeout absorbs checkpoint contention.
            connection.execute("PRAGMA journal_mode = WAL")
            connection.execute("PRAGMA busy_timeout = 5000")
            connection.executescript(SCHEMA)
            self._migrate()
            connection.commit()
        except sqlite3.OperationalError:
            # Locks, permissions and busy timeouts are runtime conditions, not
            # corruption; they keep their original error and remediation.
            connection.close()
            raise
        except sqlite3.DatabaseError as exc:
            connection.close()
            raise DatabaseCorruptionError(
                f"The speaker catalog database at {path} is unreadable or corrupt "
                f"({exc}). Integrity check: {self._probe_integrity()}. Restore the "
                "database file from a backup — see "
                "docs/operations/backup-and-restore.md — then rebuild the search index "
                "from the restored catalog (scripts/rebuild_index.py, or archive the "
                "data/indexes/speakers.faiss* files before restarting)."
            ) from exc

    def _probe_integrity(self) -> str:
        """Best-effort ``PRAGMA integrity_check`` verdict for the error message."""
        try:
            probe = sqlite3.connect(self.path)
            try:
                rows = probe.execute("PRAGMA integrity_check(10)").fetchall()
            finally:
                probe.close()
            return "; ".join(str(row[0]) for row in rows) or "no verdict"
        except sqlite3.DatabaseError:
            return "could not run (the file is not a readable database)"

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
        # Where a reference's audio came from. Null for a reference enrolled outside
        # a registered source (a CLI run, an upload), which the detail page says
        # rather than rendering an empty path.
        for column in ("source_relative_path", "data_source_id", "data_source_name"):
            if column not in columns:
                cursor.execute(
                    f"ALTER TABLE speaker_references ADD COLUMN {column} TEXT"  # noqa: S608
                )
        # The speech ranges (seconds) the reference covers, as a JSON list of
        # [start, end] pairs, so playback can seek the original file instead of
        # keeping a copy of it. Null for references enrolled before the column
        # existed; the player then starts the file from zero.
        if "speech_segments" not in columns:
            cursor.execute("ALTER TABLE speaker_references ADD COLUMN speech_segments TEXT")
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
