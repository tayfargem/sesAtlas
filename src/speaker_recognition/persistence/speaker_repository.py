from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from threading import RLock

import numpy as np

from speaker_recognition.domain.models import SpeakerProfile
from speaker_recognition.exceptions import SpeakerNotFoundError

from .database import Database


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _encode(vector: np.ndarray) -> bytes:
    return np.asarray(vector, dtype="<f4").reshape(-1).tobytes()


def _decode(value: bytes, dimension: int) -> np.ndarray:
    result = np.frombuffer(value, dtype="<f4").copy()
    if result.size != dimension:
        raise ValueError(f"Stored vector dimension {result.size} does not match {dimension}")
    return result


class SpeakerRepository:
    def __init__(self, database_path: Path):
        self.db = Database(database_path)
        self._lock = RLock()

    @property
    def catalog_revision(self) -> int:
        row = self.db.connection.execute(
            "SELECT value FROM metadata WHERE key='catalog_revision'"
        ).fetchone()
        return int(row[0])

    def _bump_revision(self, connection) -> int:
        revision = self.catalog_revision + 1
        connection.execute(
            "UPDATE metadata SET value=? WHERE key='catalog_revision'", (str(revision),)
        )
        return revision

    def upsert_profile(
        self,
        external_id: str,
        display_name: str | None,
        model_key: str,
        embedding: np.ndarray,
        reference_count: int,
        samples: list[tuple[str, str | None, float]],
    ) -> SpeakerProfile:
        value = np.asarray(embedding, dtype=np.float32).reshape(-1)
        blob = _encode(value)
        timestamp = _now()
        with self._lock, self.db.connection as connection:
            connection.execute(
                """
                INSERT INTO speakers(external_id, display_name, active, created_at, updated_at)
                VALUES (?, ?, 1, ?, ?)
                ON CONFLICT(external_id) DO UPDATE SET
                  display_name=COALESCE(excluded.display_name, speakers.display_name),
                  active=1, updated_at=excluded.updated_at
                """,
                (external_id, display_name, timestamp, timestamp),
            )
            speaker = connection.execute(
                "SELECT id FROM speakers WHERE external_id=?", (external_id,)
            ).fetchone()
            speaker_id = int(speaker[0])
            old = connection.execute(
                "SELECT id FROM speaker_profiles WHERE speaker_id=? AND model_key=?",
                (speaker_id, model_key),
            ).fetchone()
            if old:
                connection.execute("DELETE FROM enrollment_samples WHERE profile_id=?", (old[0],))
            connection.execute(
                """
                INSERT INTO speaker_profiles(
                  speaker_id, model_key, dimension, embedding, embedding_sha256,
                  reference_count, normalized, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?)
                ON CONFLICT(speaker_id, model_key) DO UPDATE SET
                  dimension=excluded.dimension, embedding=excluded.embedding,
                  embedding_sha256=excluded.embedding_sha256,
                  reference_count=excluded.reference_count, normalized=1,
                  updated_at=excluded.updated_at
                """,
                (
                    speaker_id,
                    model_key,
                    value.size,
                    blob,
                    sha256(blob).hexdigest(),
                    reference_count,
                    timestamp,
                    timestamp,
                ),
            )
            profile = connection.execute(
                "SELECT id FROM speaker_profiles WHERE speaker_id=? AND model_key=?",
                (speaker_id, model_key),
            ).fetchone()
            for source_name, audio_hash, duration in samples:
                connection.execute(
                    """INSERT INTO enrollment_samples(
                       profile_id, source_name, audio_sha256, speech_duration_seconds, created_at
                       ) VALUES (?, ?, ?, ?, ?)""",
                    (profile[0], source_name, audio_hash, duration, timestamp),
                )
            self._bump_revision(connection)
        return self.get_profile(external_id, model_key)

    def get_profile(self, external_id: str, model_key: str) -> SpeakerProfile:
        row = self.db.connection.execute(
            """
            SELECT s.id AS internal_id, s.external_id, s.display_name,
                   p.embedding, p.dimension, p.model_key, p.reference_count, p.normalized
            FROM speakers s JOIN speaker_profiles p ON p.speaker_id=s.id
            WHERE s.external_id=? AND p.model_key=? AND s.active=1
            """,
            (external_id, model_key),
        ).fetchone()
        if row is None:
            raise SpeakerNotFoundError(
                f"No active profile for speaker '{external_id}' and model '{model_key}'"
            )
        return self._row_to_profile(row)

    def list_profiles(self, model_key: str) -> list[SpeakerProfile]:
        rows = self.db.connection.execute(
            """
            SELECT s.id AS internal_id, s.external_id, s.display_name,
                   p.embedding, p.dimension, p.model_key, p.reference_count, p.normalized
            FROM speakers s JOIN speaker_profiles p ON p.speaker_id=s.id
            WHERE p.model_key=? AND s.active=1 ORDER BY s.id
            """,
            (model_key,),
        ).fetchall()
        return [self._row_to_profile(row) for row in rows]

    def list_speakers(self, include_inactive: bool = False) -> list[dict]:
        where = "" if include_inactive else "WHERE s.active=1"
        rows = self.db.connection.execute(
            f"""SELECT s.external_id, s.display_name, s.active, s.created_at, s.updated_at,
                 COUNT(p.id) AS profile_count FROM speakers s
                 LEFT JOIN speaker_profiles p ON p.speaker_id=s.id {where}
                 GROUP BY s.id ORDER BY s.external_id"""  # noqa: S608
        ).fetchall()
        return [dict(row) for row in rows]

    def delete_speaker(self, external_id: str) -> None:
        with self._lock, self.db.connection as connection:
            cursor = connection.execute(
                "UPDATE speakers SET active=0, updated_at=? WHERE external_id=? AND active=1",
                (_now(), external_id),
            )
            if cursor.rowcount == 0:
                raise SpeakerNotFoundError(f"Speaker '{external_id}' was not found")
            self._bump_revision(connection)

    @staticmethod
    def _row_to_profile(row) -> SpeakerProfile:
        return SpeakerProfile(
            internal_id=int(row["internal_id"]),
            speaker_id=str(row["external_id"]),
            display_name=row["display_name"],
            embedding=_decode(row["embedding"], int(row["dimension"])),
            model_key=str(row["model_key"]),
            dimension=int(row["dimension"]),
            reference_count=int(row["reference_count"]),
            normalized=bool(row["normalized"]),
        )

    def close(self) -> None:
        self.db.close()
