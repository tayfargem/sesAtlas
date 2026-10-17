import json
from collections.abc import Sequence
from hashlib import sha256
from pathlib import Path
from threading import RLock
from typing import Any

import numpy as np

from sa_core.exceptions import EmbeddingDimensionMismatchError, SpeakerNotFoundError
from sa_core.utils import utc_now_iso
from sa_core.utils.normalization import normalize_l2, normalize_l2_batch
from sa_core.utils.speaker_tags import ROBOT_SPEAKER_ID
from sa_speaker.types import (
    EnrollmentRun,
    EnrollmentRunSpeaker,
    SpeakerProfile,
    SpeakerReference,
    SpeakerRunWarning,
)

from .database import Database


def _now() -> str:
    """Alias for the shared clock so a row written here matches one written elsewhere."""
    return utc_now_iso()


def _encode_segments(segments: list[list[float]] | None) -> str | None:
    """Speech ranges as compact JSON; kept in one place so writes and reads agree."""
    if not segments:
        return None
    return json.dumps([[round(float(start), 3), round(float(end), 3)] for start, end in segments])


def _decode_segments(payload: str | None) -> list[list[float]] | None:
    if not payload:
        return None
    try:
        parsed = json.loads(payload)
    except ValueError:
        return None
    if not isinstance(parsed, list):
        return None
    return [
        [float(pair[0]), float(pair[1])]
        for pair in parsed
        if isinstance(pair, (list, tuple)) and len(pair) == 2
    ]


def _encode(vector: np.ndarray) -> bytes:
    return np.asarray(vector, dtype="<f4").reshape(-1).tobytes()


def _decode(value: bytes, dimension: int) -> np.ndarray:
    result = np.frombuffer(value, dtype="<f4").copy()
    if result.size != dimension:
        raise ValueError(f"Stored vector dimension {result.size} does not match {dimension}")
    return result


def _encode_config(config: dict | None) -> str | None:
    """Encode extraction config dict to JSON string."""
    if config is None:
        return None
    return json.dumps(config, sort_keys=True, ensure_ascii=False)


def _decode_config(value: str | None) -> dict | None:
    """Decode JSON string to extraction config dict."""
    if value is None:
        return None
    return json.loads(value)


class SpeakerRepository:
    def __init__(self, database_path: Path):
        self.db = Database(database_path)
        self._lock = RLock()

    @property
    def catalog_revision(self) -> int:
        # Reads share one connection with the writers, so they take the same
        # lock: without it a read can see another thread's open transaction.
        with self._lock:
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

    def _upsert_speaker(self, connection, external_id: str, display_name: str | None) -> int:
        timestamp = _now()
        connection.execute(
            """
            INSERT INTO speakers(
                external_id, display_name, active, speaker_type, created_at, updated_at
            ) VALUES (?, ?, 1, ?, ?, ?)
            ON CONFLICT(external_id) DO UPDATE SET
              display_name=COALESCE(excluded.display_name, speakers.display_name),
              active=1,
              speaker_type=CASE
                WHEN speakers.external_id=? THEN 'ROBOT'
                ELSE speakers.speaker_type
              END,
              updated_at=excluded.updated_at
            """,
            (
                external_id,
                display_name,
                "ROBOT" if external_id == ROBOT_SPEAKER_ID else "HUMAN",
                ROBOT_SPEAKER_ID,
                timestamp,
                timestamp,
            ),
        )
        row = connection.execute(
            "SELECT id FROM speakers WHERE external_id=?", (external_id,)
        ).fetchone()
        return int(row[0])

    def _load_sub_centers(
        self, model_key: str, internal_ids: Sequence[int]
    ) -> dict[int, list[np.ndarray]]:
        """Load sub-center vectors for the requested profile ids (ordered by sub_index)."""
        if not internal_ids:
            return {}
        placeholders = ", ".join("?" for _ in internal_ids)
        with self._lock:
            rows = self.db.connection.execute(
                f"""SELECT profile_id, sub_index, dimension, embedding
                    FROM speaker_sub_centers
                    WHERE profile_id IN ({placeholders})
                    ORDER BY profile_id, sub_index""",  # noqa: S608
                [int(item) for item in internal_ids],
            ).fetchall()
        grouped: dict[int, list[np.ndarray]] = {}
        for row in rows:
            grouped.setdefault(int(row["profile_id"]), []).append(
                _decode(row["embedding"], int(row["dimension"]))
            )
        return grouped

    def add_reference(
        self,
        external_id: str,
        display_name: str | None,
        model_key: str,
        embedding: np.ndarray,
        *,
        audio_sha256: str,
        source_name: str,
        recording_id: str | None,
        channel_index: int,
        speech_duration_seconds: float,
        vad_activity_ratio: float,
        clipping_ratio: float,
        quality_score: float,
        snr_db: float = 0.0,
        extraction_config: dict | None = None,
        config_fingerprint: str | None = None,
        source_relative_path: str | None = None,
        data_source_id: str | None = None,
        data_source_name: str | None = None,
        speech_segments: list[list[float]] | None = None,
    ) -> tuple[SpeakerReference, bool]:
        value = normalize_l2(embedding)
        blob = _encode(value)
        timestamp = _now()
        with self._lock, self.db.connection as connection:
            speaker_id = self._upsert_speaker(connection, external_id, display_name)
            existing = connection.execute(
                """SELECT id FROM speaker_references
                   WHERE speaker_id=? AND model_key=? AND audio_sha256=? AND channel_index=?""",
                (speaker_id, model_key, audio_sha256, channel_index),
            ).fetchone()
            inserted = existing is None
            if inserted:
                connection.execute(
                    """
                    INSERT INTO speaker_references(
                      speaker_id, model_key, dimension, embedding, embedding_sha256,
                      audio_sha256, source_name, recording_id, channel_index,
                      speech_duration_seconds, vad_activity_ratio, snr_db, clipping_ratio,
                      quality_score, active, normalized, created_at, updated_at,
                      extraction_config, config_fingerprint,
                      source_relative_path, data_source_id, data_source_name,
                      speech_segments
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 1,
                              ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        speaker_id,
                        model_key,
                        value.size,
                        blob,
                        sha256(blob).hexdigest(),
                        audio_sha256,
                        source_name,
                        recording_id,
                        channel_index,
                        speech_duration_seconds,
                        vad_activity_ratio,
                        snr_db,
                        clipping_ratio,
                        quality_score,
                        timestamp,
                        timestamp,
                        _encode_config(extraction_config),
                        config_fingerprint,
                        source_relative_path,
                        data_source_id,
                        data_source_name,
                        _encode_segments(speech_segments),
                    ),
                )
            row = connection.execute(
                """SELECT r.*, s.external_id, s.display_name
                   FROM speaker_references r JOIN speakers s ON s.id=r.speaker_id
                   WHERE r.speaker_id=? AND r.model_key=? AND r.audio_sha256=?
                     AND r.channel_index=?""",
                (speaker_id, model_key, audio_sha256, channel_index),
            ).fetchone()
        return self._row_to_reference(row), inserted

    def select_active_references(
        self,
        external_id: str,
        model_key: str,
        *,
        limit: int,
        quality_weight: float,
        diversity_weight: float,
    ) -> SpeakerProfile:
        references = self.list_references(model_key, external_id, active_only=False)
        if not references:
            raise SpeakerNotFoundError(
                f"No references for speaker '{external_id}' and model '{model_key}'"
            )
        ordered = sorted(references, key=lambda item: (-item.quality_score, item.internal_id))
        selected: list[SpeakerReference] = []
        remaining = ordered.copy()
        while remaining and len(selected) < limit:
            if not selected:
                chosen = remaining[0]
            else:
                selected_matrix = normalize_l2_batch(
                    np.stack([item.embedding for item in selected])
                )
                chosen = max(
                    remaining,
                    key=lambda item: (
                        quality_weight * item.quality_score
                        + diversity_weight
                        * (1.0 - float(np.max(selected_matrix @ normalize_l2(item.embedding)))),
                        -item.internal_id,
                    ),
                )
            selected.append(chosen)
            remaining.remove(chosen)
        selected_ids = {item.internal_id for item in selected}
        weights = np.asarray([max(item.quality_score, 1e-6) for item in selected], dtype=np.float32)
        centroid = normalize_l2(
            np.average(
                normalize_l2_batch(np.stack([item.embedding for item in selected])),
                axis=0,
                weights=weights,
            )
        )
        blob = _encode(centroid)
        timestamp = _now()
        speaker_internal_id = references[0].speaker_internal_id
        with self._lock, self.db.connection as connection:
            connection.execute(
                """UPDATE speaker_references SET active=0, updated_at=?
                   WHERE speaker_id=? AND model_key=?""",
                (timestamp, speaker_internal_id, model_key),
            )
            connection.executemany(
                "UPDATE speaker_references SET active=1, updated_at=? WHERE id=?",
                [(timestamp, identifier) for identifier in sorted(selected_ids)],
            )
            connection.execute(
                """
                INSERT INTO speaker_profiles(
                  speaker_id, model_key, dimension, embedding, embedding_sha256,
                  reference_count, normalized, created_at, updated_at,
                  extraction_config, config_fingerprint
                ) VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?)
                ON CONFLICT(speaker_id, model_key) DO UPDATE SET
                  dimension=excluded.dimension, embedding=excluded.embedding,
                  embedding_sha256=excluded.embedding_sha256,
                  reference_count=excluded.reference_count, normalized=1,
                  updated_at=excluded.updated_at,
                  extraction_config=excluded.extraction_config,
                  config_fingerprint=excluded.config_fingerprint
                """,
                (
                    speaker_internal_id,
                    model_key,
                    centroid.size,
                    blob,
                    sha256(blob).hexdigest(),
                    len(selected),
                    timestamp,
                    timestamp,
                    _encode_config(references[0].extraction_config),
                    references[0].config_fingerprint,
                ),
            )
            profile_row = connection.execute(
                "SELECT id FROM speaker_profiles WHERE speaker_id=? AND model_key=?",
                (speaker_internal_id, model_key),
            ).fetchone()
            # The active reference set changed, so any persisted sub-centers are stale.
            connection.execute(
                "DELETE FROM speaker_sub_centers WHERE profile_id=?", (int(profile_row[0]),)
            )
            self._bump_revision(connection)
        return self.get_profile(external_id, model_key)

    def list_references(
        self,
        model_key: str,
        external_id: str | None = None,
        *,
        active_only: bool = True,
    ) -> list[SpeakerReference]:
        clauses = ["r.model_key=?", "s.active=1"]
        values: list[object] = [model_key]
        if external_id is not None:
            clauses.append("s.external_id=?")
            values.append(external_id)
        if active_only:
            clauses.append("r.active=1")
        with self._lock:
            rows = self.db.connection.execute(
                f"""SELECT r.*, s.external_id, s.display_name
                    FROM speaker_references r JOIN speakers s ON s.id=r.speaker_id
                    WHERE {" AND ".join(clauses)} ORDER BY r.id""",  # noqa: S608
                values,
            ).fetchall()
        return [self._row_to_reference(row) for row in rows]

    def get_active_references(self, external_id: str, model_key: str) -> list[SpeakerReference]:
        references = self.list_references(model_key, external_id, active_only=True)
        if not references:
            raise SpeakerNotFoundError(
                f"No active references for speaker '{external_id}' and model '{model_key}'"
            )
        return references

    def upsert_profile(
        self,
        external_id: str,
        display_name: str | None,
        model_key: str,
        embedding: np.ndarray,
        reference_count: int,
        samples: list[tuple[str, str | None, float]],
        extraction_config: dict | None = None,
        config_fingerprint: str | None = None,
    ) -> SpeakerProfile:
        value = np.asarray(embedding, dtype=np.float32).reshape(-1)
        blob = _encode(value)
        timestamp = _now()
        with self._lock, self.db.connection as connection:
            connection.execute(
                """
                INSERT INTO speakers(
                    external_id, display_name, active, speaker_type, created_at, updated_at
                ) VALUES (?, ?, 1, ?, ?, ?)
                ON CONFLICT(external_id) DO UPDATE SET
                  display_name=COALESCE(excluded.display_name, speakers.display_name),
                  active=1,
                  speaker_type=CASE
                    WHEN speakers.external_id=? THEN 'ROBOT'
                    ELSE speakers.speaker_type
                  END,
                  updated_at=excluded.updated_at
                """,
                (
                    external_id,
                    display_name,
                    "ROBOT" if external_id == ROBOT_SPEAKER_ID else "HUMAN",
                    ROBOT_SPEAKER_ID,
                    timestamp,
                    timestamp,
                ),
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
                  reference_count, normalized, created_at, updated_at,
                  extraction_config, config_fingerprint
                ) VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?)
                ON CONFLICT(speaker_id, model_key) DO UPDATE SET
                  dimension=excluded.dimension, embedding=excluded.embedding,
                  embedding_sha256=excluded.embedding_sha256,
                  reference_count=excluded.reference_count, normalized=1,
                  updated_at=excluded.updated_at,
                  extraction_config=excluded.extraction_config,
                  config_fingerprint=excluded.config_fingerprint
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
                    _encode_config(extraction_config),
                    config_fingerprint,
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
            connection.execute(
                "DELETE FROM speaker_sub_centers WHERE profile_id=?", (int(profile[0]),)
            )
            self._bump_revision(connection)
        return self.get_profile(external_id, model_key)

    def upsert_sub_centers(
        self,
        external_id: str,
        model_key: str,
        sub_centers: Sequence[np.ndarray],
    ) -> bool:
        """Replace the speaker's persisted sub-centers.

        Returns True only when the stored vectors actually changed; identical input is
        a no-op that does not bump the catalog revision. Vectors are L2-normalized on
        write so the search backends always receive unit vectors.
        """
        values = [_encode(normalize_l2(vector)) for vector in sub_centers]
        hashes = [sha256(blob).hexdigest() for blob in values]
        with self._lock, self.db.connection as connection:
            profile = connection.execute(
                """SELECT p.id, p.dimension FROM speaker_profiles p
                   JOIN speakers s ON s.id=p.speaker_id
                   WHERE s.external_id=? AND p.model_key=? AND s.active=1""",
                (external_id, model_key),
            ).fetchone()
            if profile is None:
                raise SpeakerNotFoundError(
                    f"No active profile for speaker '{external_id}' and model '{model_key}'"
                )
            profile_id = int(profile[0])
            dimension = int(profile[1])
            for value in values:
                if len(value) != dimension * 4:
                    raise EmbeddingDimensionMismatchError(
                        "Sub-center dimension does not match the speaker profile"
                    )
            existing = [
                str(row[0])
                for row in connection.execute(
                    """SELECT embedding_sha256 FROM speaker_sub_centers
                       WHERE profile_id=? ORDER BY sub_index""",
                    (profile_id,),
                ).fetchall()
            ]
            if existing == hashes:
                return False
            connection.execute("DELETE FROM speaker_sub_centers WHERE profile_id=?", (profile_id,))
            connection.executemany(
                """INSERT INTO speaker_sub_centers(
                   profile_id, sub_index, dimension, embedding, embedding_sha256
                   ) VALUES (?, ?, ?, ?, ?)""",
                [
                    (profile_id, index, dimension, blob, digest)
                    for index, (blob, digest) in enumerate(zip(values, hashes, strict=True))
                ],
            )
            self._bump_revision(connection)
        return True

    def clear_sub_centers(self, model_key: str) -> int:
        """Remove persisted sub-centers for every active profile of ``model_key``.

        Used when the configured profile approach no longer needs sub-centers. Returns
        the number of deleted rows; the catalog revision bumps only when rows changed.
        """
        with self._lock, self.db.connection as connection:
            cursor = connection.execute(
                """DELETE FROM speaker_sub_centers WHERE profile_id IN (
                     SELECT p.id FROM speaker_profiles p
                     JOIN speakers s ON s.id=p.speaker_id
                     WHERE p.model_key=? AND s.active=1
                   )""",
                (model_key,),
            )
            if cursor.rowcount:
                self._bump_revision(connection)
        return int(cursor.rowcount)

    def get_profile(self, external_id: str, model_key: str) -> SpeakerProfile:
        with self._lock:
            row = self.db.connection.execute(
                """
                SELECT s.id AS internal_id, s.external_id, s.display_name,
                       p.id AS profile_id,
                       p.embedding, p.dimension, p.model_key, p.reference_count, p.normalized,
                       p.extraction_config, p.config_fingerprint,
                       p.created_at, p.updated_at
                FROM speakers s JOIN speaker_profiles p ON p.speaker_id=s.id
                WHERE s.external_id=? AND p.model_key=? AND s.active=1
                """,
                (external_id, model_key),
            ).fetchone()
            if row is None:
                raise SpeakerNotFoundError(
                    f"No active profile for speaker '{external_id}' and model '{model_key}'"
                )
            sub_centers = self._load_sub_centers(model_key, [int(row["profile_id"])])
            return self._row_to_profile(row, sub_centers.get(int(row["profile_id"]), []))

    def list_profiles(self, model_key: str) -> list[SpeakerProfile]:
        with self._lock:
            rows = self.db.connection.execute(
                """
                SELECT s.id AS internal_id, s.external_id, s.display_name,
                       p.id AS profile_id,
                       p.embedding, p.dimension, p.model_key, p.reference_count, p.normalized,
                       p.extraction_config, p.config_fingerprint,
                       p.created_at, p.updated_at
                FROM speakers s JOIN speaker_profiles p ON p.speaker_id=s.id
                WHERE p.model_key=? AND s.active=1 ORDER BY s.id
                """,
                (model_key,),
            ).fetchall()
            sub_centers = self._load_sub_centers(
                model_key, [int(row["profile_id"]) for row in rows]
            )
            return [
                self._row_to_profile(row, sub_centers.get(int(row["profile_id"]), []))
                for row in rows
            ]

    def list_speakers(self, include_inactive: bool = False) -> list[dict]:
        where = "" if include_inactive else "WHERE s.active=1"
        with self._lock:
            rows = self.db.connection.execute(
                f"""SELECT s.external_id, s.display_name, s.speaker_type, s.active,
                     s.created_at, s.updated_at,
                     COUNT(p.id) AS profile_count FROM speakers s
                     LEFT JOIN speaker_profiles p ON p.speaker_id=s.id {where}
                     GROUP BY s.id ORDER BY s.external_id"""  # noqa: S608
            ).fetchall()
        return [dict(row) for row in rows]

    def set_speaker_type(self, external_id: str, speaker_type: str) -> dict:
        """Set the reserved catalog tag while preserving the speaker identity."""
        normalized = speaker_type.strip().upper()
        if normalized not in {"HUMAN", "ROBOT"}:
            raise ValueError("speaker_type must be HUMAN or ROBOT")
        if external_id == ROBOT_SPEAKER_ID and normalized != "ROBOT":
            raise ValueError("The reserved ROBOT profile cannot be untagged")
        with self._lock, self.db.connection as connection:
            cursor = connection.execute(
                "UPDATE speakers SET speaker_type=?, updated_at=? WHERE external_id=? AND active=1",
                (normalized, _now(), external_id),
            )
            if cursor.rowcount != 1:
                raise SpeakerNotFoundError(f"Speaker '{external_id}' was not found")
            row = connection.execute(
                "SELECT external_id, display_name, speaker_type, active, created_at, updated_at "
                "FROM speakers WHERE external_id=?",
                (external_id,),
            ).fetchone()
        return dict(row)

    def has_speaker(self, external_id: str) -> bool:
        """Return True when a speaker row exists for the id regardless of active state."""
        with self._lock:
            row = self.db.connection.execute(
                "SELECT 1 FROM speakers WHERE external_id=?", (external_id,)
            ).fetchone()
            return row is not None

    def list_speaker_model_stats(self) -> dict[str, list[dict]]:
        """Aggregate per-model profile/reference evidence for every speaker."""
        with self._lock:
            rows = self.db.connection.execute(
                """
                SELECT s.external_id, p.model_key, p.dimension,
                       COUNT(p.id) AS profile_count,
                       (SELECT COUNT(*) FROM speaker_references r
                         WHERE r.speaker_id=p.speaker_id AND r.model_key=p.model_key
                       ) AS reference_count
                FROM speaker_profiles p JOIN speakers s ON s.id=p.speaker_id
                GROUP BY p.speaker_id, p.model_key ORDER BY s.external_id, p.model_key
                """
            ).fetchall()
        stats: dict[str, list[dict]] = {}
        for row in rows:
            stats.setdefault(str(row["external_id"]), []).append(
                {
                    "model_key": str(row["model_key"]),
                    "dimension": int(row["dimension"]),
                    "profile_count": int(row["profile_count"]),
                    "reference_count": int(row["reference_count"]),
                }
            )
        return stats

    def speech_duration_by_speaker(self, *, active_only: bool = False) -> dict[str, float]:
        """Total enrolled speech seconds per speaker, for the catalog's record lists.

        Summed over every embedding model, so a speaker enrolled twice shows the
        audio it actually holds rather than one model's share. This is a stored
        figure: the enrollment audio itself is not kept, so this cannot be probed
        from disk the way a source's files can.
        """
        clause = "WHERE s.active=1" if active_only else ""
        with self._lock:
            rows = self.db.connection.execute(
                f"""SELECT s.external_id, COALESCE(SUM(r.speech_duration_seconds), 0)
                    FROM speakers s
                    LEFT JOIN speaker_references r ON r.speaker_id=s.id
                    {clause}
                    GROUP BY s.id"""  # noqa: S608 - clause is a fixed literal, no input
            ).fetchall()
        return {str(row[0]): float(row[1]) for row in rows}

    def set_speakers_active(self, external_ids: Sequence[str], active: bool) -> list[str]:
        """Soft-delete or restore many speakers in one transaction.

        Returns the ids that actually changed state; unknown or already-in-state
        ids are omitted. The catalog revision bumps at most once.
        """
        updated: list[str] = []
        with self._lock, self.db.connection as connection:
            for external_id in external_ids:
                cursor = connection.execute(
                    """UPDATE speakers SET active=?, updated_at=?
                       WHERE external_id=? AND active<>?""",
                    (int(active), _now(), external_id, int(active)),
                )
                if cursor.rowcount:
                    updated.append(external_id)
            if updated:
                self._bump_revision(connection)
        return updated

    def merge_speakers(self, source_external_id: str, target_external_id: str) -> dict:
        """Absorb ``source`` into ``target`` by moving all reference evidence.

        References are re-pointed to the target speaker row (conflicting
        duplicates of identical audio are dropped), source profiles are removed
        so centroids can be recomputed, and the source row is hard-deleted.
        Returns a summary of what moved; callers must rebuild centroids/index.
        """
        if source_external_id == target_external_id:
            raise ValueError("Cannot merge a speaker into itself")
        with self._lock, self.db.connection as connection:
            source = connection.execute(
                "SELECT id, display_name FROM speakers WHERE external_id=?",
                (source_external_id,),
            ).fetchone()
            target = connection.execute(
                "SELECT id, display_name FROM speakers WHERE external_id=?",
                (target_external_id,),
            ).fetchone()
            if source is None or target is None:
                raise SpeakerNotFoundError(
                    f"Speaker '{source_external_id if source is None else target_external_id}'"
                    " was not found"
                )
            source_id, target_id = int(source["id"]), int(target["id"])
            dropped_duplicates = connection.execute(
                """DELETE FROM speaker_references WHERE speaker_id=? AND EXISTS (
                     SELECT 1 FROM speaker_references t
                     WHERE t.speaker_id=? AND t.model_key=speaker_references.model_key
                       AND t.audio_sha256=speaker_references.audio_sha256
                       AND t.channel_index=speaker_references.channel_index
                   )""",
                (source_id, target_id),
            ).rowcount
            moved_models = [
                str(row["model_key"])
                for row in connection.execute(
                    "SELECT DISTINCT model_key FROM speaker_references WHERE speaker_id=?",
                    (source_id,),
                ).fetchall()
            ]
            moved = connection.execute(
                "UPDATE speaker_references SET speaker_id=? WHERE speaker_id=?",
                (target_id, source_id),
            ).rowcount
            deleted_profiles = connection.execute(
                "DELETE FROM speaker_profiles WHERE speaker_id=?", (source_id,)
            ).rowcount
            connection.execute(
                """UPDATE speakers SET display_name=COALESCE(display_name, ?), updated_at=?
                   WHERE id=?""",
                (source["display_name"], _now(), target_id),
            )
            connection.execute("DELETE FROM speakers WHERE id=?", (source_id,))
            self._bump_revision(connection)
        return {
            "moved_reference_count": int(moved),
            "dropped_duplicate_count": int(dropped_duplicates),
            "deleted_profile_count": int(deleted_profiles),
            "model_keys": sorted(moved_models),
        }

    def delete_speaker(self, external_id: str) -> None:
        with self._lock, self.db.connection as connection:
            cursor = connection.execute(
                "UPDATE speakers SET active=0, updated_at=? WHERE external_id=? AND active=1",
                (_now(), external_id),
            )
            if cursor.rowcount == 0:
                raise SpeakerNotFoundError(f"Speaker '{external_id}' was not found")
            self._bump_revision(connection)

    def restore_speaker(self, external_id: str) -> None:
        """Reactivate a soft-deleted speaker together with its profiles and references."""
        with self._lock, self.db.connection as connection:
            cursor = connection.execute(
                "UPDATE speakers SET active=1, updated_at=? WHERE external_id=? AND active=0",
                (_now(), external_id),
            )
            if cursor.rowcount == 0:
                raise SpeakerNotFoundError(
                    f"Speaker '{external_id}' was not found or already active"
                )
            self._bump_revision(connection)

    def purge_speaker(self, external_id: str) -> dict:
        """Hard-delete a speaker and every stored trace of it; return a summary.

        Complements :meth:`delete_speaker`: rows are removed, not flagged, so
        the operation serves data-destruction requests (for example a "right
        to be forgotten") that retaining embeddings, references, sample
        metadata or run history would violate. Works for active and
        soft-deleted speakers alike; raises ``SpeakerNotFoundError`` for an
        unknown id. The caller must rebuild the search index and purge any
        retained reference audio — the repository does not know the audio
        store's location.
        """
        with self._lock, self.db.connection as connection:
            speaker = connection.execute(
                "SELECT id FROM speakers WHERE external_id=?", (external_id,)
            ).fetchone()
            if speaker is None:
                raise SpeakerNotFoundError(f"Speaker '{external_id}' was not found")
            internal_id = int(speaker[0])
            profile_ids = [
                int(row[0])
                for row in connection.execute(
                    "SELECT id FROM speaker_profiles WHERE speaker_id=?", (internal_id,)
                )
            ]
            removed_references = connection.execute(
                "DELETE FROM speaker_references WHERE speaker_id=?", (internal_id,)
            ).rowcount
            removed_samples = 0
            removed_sub_centers = 0
            for profile_id in profile_ids:
                removed_samples += connection.execute(
                    "DELETE FROM enrollment_samples WHERE profile_id=?", (profile_id,)
                ).rowcount
                removed_sub_centers += connection.execute(
                    "DELETE FROM speaker_sub_centers WHERE profile_id=?", (profile_id,)
                ).rowcount
            connection.execute("DELETE FROM speaker_profiles WHERE speaker_id=?", (internal_id,))
            removed_run_rows = connection.execute(
                "DELETE FROM enrollment_run_speakers WHERE speaker_id=?", (external_id,)
            ).rowcount
            removed_warnings = connection.execute(
                "DELETE FROM speaker_run_warnings WHERE speaker_id=?", (external_id,)
            ).rowcount
            connection.execute("DELETE FROM speakers WHERE id=?", (internal_id,))
            self._bump_revision(connection)
        return {
            "profileCount": len(profile_ids),
            "referenceCount": int(removed_references),
            "sampleCount": int(removed_samples),
            "subCenterCount": int(removed_sub_centers),
            "runRowCount": int(removed_run_rows),
            "warningCount": int(removed_warnings),
        }

    def update_display_name(self, external_id: str, display_name: str | None) -> dict:
        """Update only the display name. Metadata change: catalog revision is untouched."""
        cleaned = display_name.strip() or None if display_name is not None else None
        with self._lock, self.db.connection as connection:
            cursor = connection.execute(
                "UPDATE speakers SET display_name=?, updated_at=? WHERE external_id=? AND active=1",
                (cleaned, _now(), external_id),
            )
            if cursor.rowcount == 0:
                raise SpeakerNotFoundError(f"Speaker '{external_id}' was not found")
            row = connection.execute(
                """SELECT s.external_id, s.display_name, s.active, s.created_at, s.updated_at,
                          COUNT(p.id) AS profile_count
                   FROM speakers s LEFT JOIN speaker_profiles p ON p.speaker_id=s.id
                   WHERE s.external_id=? GROUP BY s.id""",
                (external_id,),
            ).fetchone()
            return dict(row)

    def delete_reference(
        self, external_id: str, model_key: str, reference_internal_id: int
    ) -> None:
        """Hard-delete one reference row; the caller must re-select actives and rebuild."""
        with self._lock, self.db.connection as connection:
            speaker = connection.execute(
                "SELECT id FROM speakers WHERE external_id=?", (external_id,)
            ).fetchone()
            if speaker is None:
                raise SpeakerNotFoundError(f"Speaker '{external_id}' was not found")
            cursor = connection.execute(
                "DELETE FROM speaker_references WHERE id=? AND speaker_id=? AND model_key=?",
                (int(reference_internal_id), int(speaker[0]), model_key),
            )
            if cursor.rowcount == 0:
                raise SpeakerNotFoundError(
                    f"Reference '{reference_internal_id}' was not found for speaker '{external_id}'"
                )
            self._bump_revision(connection)

    def delete_references(self, external_id: str, model_key: str) -> None:
        """Remove reference-level evidence when switching a profile to centroid-only mode."""
        with self._lock, self.db.connection as connection:
            speaker = connection.execute(
                "SELECT id FROM speakers WHERE external_id=?", (external_id,)
            ).fetchone()
            if speaker is None:
                raise SpeakerNotFoundError(f"Speaker '{external_id}' was not found")
            cursor = connection.execute(
                "DELETE FROM speaker_references WHERE speaker_id=? AND model_key=?",
                (int(speaker[0]), model_key),
            )
            if cursor.rowcount:
                self._bump_revision(connection)

    @staticmethod
    def _row_to_profile(row, sub_centers: list[np.ndarray] | None = None) -> SpeakerProfile:
        return SpeakerProfile(
            internal_id=int(row["internal_id"]),
            speaker_id=str(row["external_id"]),
            display_name=row["display_name"],
            embedding=_decode(row["embedding"], int(row["dimension"])),
            model_key=str(row["model_key"]),
            dimension=int(row["dimension"]),
            reference_count=int(row["reference_count"]),
            normalized=bool(row["normalized"]),
            extraction_config=_decode_config(row["extraction_config"]),
            config_fingerprint=row["config_fingerprint"],
            sub_centers=list(sub_centers) if sub_centers else [],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _row_to_reference(row) -> SpeakerReference:
        return SpeakerReference(
            internal_id=int(row["id"]),
            speaker_internal_id=int(row["speaker_id"]),
            speaker_id=str(row["external_id"]),
            display_name=row["display_name"],
            embedding=_decode(row["embedding"], int(row["dimension"])),
            model_key=str(row["model_key"]),
            dimension=int(row["dimension"]),
            audio_sha256=str(row["audio_sha256"]),
            source_name=str(row["source_name"]),
            recording_id=row["recording_id"],
            channel_index=int(row["channel_index"]),
            speech_duration_seconds=float(row["speech_duration_seconds"]),
            vad_activity_ratio=float(row["vad_activity_ratio"]),
            snr_db=float(row["snr_db"]),
            clipping_ratio=float(row["clipping_ratio"]),
            quality_score=float(row["quality_score"]),
            active=bool(row["active"]),
            normalized=bool(row["normalized"]),
            extraction_config=_decode_config(row["extraction_config"]),
            config_fingerprint=row["config_fingerprint"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            source_relative_path=row["source_relative_path"],
            data_source_id=row["data_source_id"],
            data_source_name=row["data_source_name"],
            speech_segments=(
                _decode_segments(row["speech_segments"])
                if row["speech_segments"] is not None
                else None
            ),
        )

    def speaker_record(self, external_id: str) -> dict[str, Any]:
        """One speaker's stored row, active or not.

        :meth:`list_speakers` is the catalog's view and reads whole tables; the
        detail page wants a single speaker and must still render one that was
        soft-deleted, since an inactive speaker is worth inspecting before a
        merge or a restore decision.
        """
        with self._lock:
            row = self.db.connection.execute(
                """SELECT external_id, display_name, speaker_type, active,
                          created_at, updated_at
                   FROM speakers WHERE external_id=?""",
                (external_id,),
            ).fetchone()
        if row is None:
            raise SpeakerNotFoundError(f"Speaker '{external_id}' was not found")
        return dict(row)

    def start_enrollment_run(
        self,
        run_id: str,
        *,
        source_kind: str,
        settings: dict[str, Any],
        model_key: str,
        data_source_id: str | None = None,
        data_source_name: str | None = None,
    ) -> EnrollmentRun:
        """Open an enrollment run row holding the settings it will use."""
        timestamp = _now()
        with self._lock, self.db.connection as connection:
            connection.execute(
                """INSERT OR REPLACE INTO enrollment_runs(
                     id, created_at, source_kind, data_source_id, data_source_name,
                     settings, model_key
                   ) VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    run_id,
                    timestamp,
                    source_kind,
                    data_source_id,
                    data_source_name,
                    json.dumps(settings, sort_keys=True, ensure_ascii=False),
                    model_key,
                ),
            )
        return EnrollmentRun(
            id=run_id,
            created_at=timestamp,
            source_kind=source_kind,
            settings=dict(settings),
            model_key=model_key,
            data_source_id=data_source_id,
            data_source_name=data_source_name,
        )

    def record_enrollment_speaker(
        self,
        run_id: str,
        speaker_id: str,
        *,
        status: str,
        is_new: bool = False,
        file_count: int = 0,
        speech_duration_seconds: float | None = None,
        display_name: str | None = None,
    ) -> None:
        """Record one speaker's outcome in a run."""
        with self._lock, self.db.connection as connection:
            connection.execute(
                """INSERT OR REPLACE INTO enrollment_run_speakers(
                     run_id, speaker_id, status, is_new, file_count,
                     speech_duration_seconds, display_name, created_at
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    run_id,
                    speaker_id,
                    status,
                    int(is_new),
                    file_count,
                    speech_duration_seconds,
                    display_name,
                    _now(),
                ),
            )

    def record_run_warnings(
        self, run_id: str, speaker_id: str, warnings: Sequence[tuple[str, str]]
    ) -> None:
        """Keep the per-file skip reasons a run produced.

        ``warnings`` is ``(source_name, reason)``; the reason text is stored
        verbatim because it is a historical record and is only ever rendered.
        """
        if not warnings:
            return
        timestamp = _now()
        with self._lock, self.db.connection as connection:
            connection.executemany(
                """INSERT INTO speaker_run_warnings(
                     run_id, speaker_id, source_name, reason, created_at
                   ) VALUES (?, ?, ?, ?, ?)""",
                [
                    (run_id, speaker_id, str(name), str(reason), timestamp)
                    for name, reason in warnings
                ],
            )

    def finish_enrollment_run(
        self, run_id: str, *, total_speakers: int, enrolled_count: int, failed_count: int
    ) -> None:
        """Write a run's outcome counters."""
        with self._lock, self.db.connection as connection:
            connection.execute(
                """UPDATE enrollment_runs
                   SET total_speakers=?, enrolled_count=?, failed_count=?
                   WHERE id=?""",
                (total_speakers, enrolled_count, failed_count, run_id),
            )

    def _row_to_run(self, row) -> EnrollmentRun:
        return EnrollmentRun(
            id=str(row["id"]),
            created_at=str(row["created_at"]),
            source_kind=str(row["source_kind"]),
            settings=json.loads(row["settings"]),
            model_key=str(row["model_key"]),
            data_source_id=row["data_source_id"],
            data_source_name=row["data_source_name"],
            total_speakers=int(row["total_speakers"]),
            enrolled_count=int(row["enrolled_count"]),
            failed_count=int(row["failed_count"]),
        )

    def get_enrollment_run(self, run_id: str) -> EnrollmentRun | None:
        with self._lock:
            row = self.db.connection.execute(
                "SELECT * FROM enrollment_runs WHERE id=?", (run_id,)
            ).fetchone()
        return self._row_to_run(row) if row is not None else None

    def list_runs_for_speaker(self, external_id: str) -> list[EnrollmentRun]:
        """Runs that touched a speaker, newest first, with their per-speaker rows."""
        with self._lock:
            run_rows = self.db.connection.execute(
                """SELECT r.* FROM enrollment_runs r
                   JOIN enrollment_run_speakers s ON s.run_id = r.id
                   WHERE s.speaker_id=?
                   ORDER BY r.created_at DESC, r.id DESC""",
                (external_id,),
            ).fetchall()
            runs = [self._row_to_run(row) for row in run_rows]
            if not runs:
                return []
            placeholders = ", ".join("?" for _ in runs)
            speaker_rows = self.db.connection.execute(
                f"""SELECT * FROM enrollment_run_speakers
                    WHERE run_id IN ({placeholders}) AND speaker_id=?
                    ORDER BY run_id""",  # noqa: S608 - placeholders are "?" per bound value
                [*[run.id for run in runs], external_id],
            ).fetchall()
        outcomes: dict[str, EnrollmentRunSpeaker] = {}
        for row in speaker_rows:
            outcomes[str(row["run_id"])] = EnrollmentRunSpeaker(
                run_id=str(row["run_id"]),
                speaker_id=str(row["speaker_id"]),
                status=str(row["status"]),
                created_at=str(row["created_at"]),
                is_new=bool(row["is_new"]),
                file_count=int(row["file_count"]),
                speech_duration_seconds=row["speech_duration_seconds"],
                display_name=row["display_name"],
            )
        return [run for run in runs if run.id in outcomes]

    def list_run_outcome(self, run_id: str, external_id: str) -> EnrollmentRunSpeaker | None:
        with self._lock:
            row = self.db.connection.execute(
                "SELECT * FROM enrollment_run_speakers WHERE run_id=? AND speaker_id=?",
                (run_id, external_id),
            ).fetchone()
        if row is None:
            return None
        return EnrollmentRunSpeaker(
            run_id=str(row["run_id"]),
            speaker_id=str(row["speaker_id"]),
            status=str(row["status"]),
            created_at=str(row["created_at"]),
            is_new=bool(row["is_new"]),
            file_count=int(row["file_count"]),
            speech_duration_seconds=row["speech_duration_seconds"],
            display_name=row["display_name"],
        )

    def list_run_warnings(self, external_id: str, *, limit: int = 200) -> list[SpeakerRunWarning]:
        """A speaker's recorded skip reasons, newest run first."""
        with self._lock:
            rows = self.db.connection.execute(
                """SELECT w.run_id, w.speaker_id, w.source_name, w.reason, w.created_at
                   FROM speaker_run_warnings w
                   JOIN enrollment_runs r ON r.id = w.run_id
                   WHERE w.speaker_id=?
                   ORDER BY r.created_at DESC, w.id DESC LIMIT ?""",
                (external_id, int(limit)),
            ).fetchall()
        return [
            SpeakerRunWarning(
                run_id=str(row["run_id"]),
                speaker_id=str(row["speaker_id"]),
                source_name=str(row["source_name"]),
                reason=str(row["reason"]),
                created_at=str(row["created_at"]),
            )
            for row in rows
        ]

    def close(self) -> None:
        self.db.close()
