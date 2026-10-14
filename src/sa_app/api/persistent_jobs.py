"""Durable SQLite storage for background-job progress and outcomes."""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from .instance_guard import process_alive


class JobStore:
    """Persist job snapshots without storing audio, embeddings, or credentials.

    The store is intentionally small: one row per job and a JSON snapshot column
    keeps the schema stable while progress payloads evolve. Finished jobs are
    pruned to the ``retention`` newest rows so the database stays bounded.
    """

    TERMINAL_STATES = ("completed", "failed", "cancelled")

    def __init__(self, path: Path, *, retention: int = 500) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._retention = retention
        with self._connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS jobs (
                    job_id TEXT PRIMARY KEY,
                    request_id TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    state TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    snapshot TEXT NOT NULL,
                    owner_pid INTEGER
                )
                """
            )
            columns = {row[1] for row in connection.execute("PRAGMA table_info(jobs)").fetchall()}
            if "owner_pid" not in columns:
                connection.execute("ALTER TABLE jobs ADD COLUMN owner_pid INTEGER")
            self._prune(connection)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        """Open a connection that commits on success and always closes.

        ``with connection:`` alone is only the transaction boundary; the
        connection itself stays open, so every save/get/list would leak one
        until garbage collection claimed it.
        """
        connection = sqlite3.connect(self.path, timeout=10)
        try:
            connection.execute("PRAGMA journal_mode=WAL")
            with connection:
                yield connection
        finally:
            connection.close()

    def save(self, job_id: str, request_id: str, kind: str, snapshot: dict[str, Any]) -> None:
        now = time.time()
        encoded = json.dumps(snapshot, ensure_ascii=False, sort_keys=True)
        with self._lock, self._connect() as connection:
            connection.execute(
                """
                INSERT INTO jobs(job_id, request_id, kind, state, created_at,
                                 updated_at, snapshot, owner_pid)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(job_id) DO UPDATE SET
                    request_id=excluded.request_id,
                    kind=excluded.kind,
                    state=excluded.state,
                    updated_at=excluded.updated_at,
                    snapshot=excluded.snapshot,
                    owner_pid=excluded.owner_pid
                """,
                (job_id, request_id, kind, snapshot["state"], now, now, encoded, os.getpid()),
            )
            if snapshot["state"] in self.TERMINAL_STATES:
                self._prune(connection)

    def _prune(self, connection: sqlite3.Connection) -> int:
        """Delete the oldest finished jobs beyond the retention cap.

        Running and paused rows are never touched: they belong to a live
        process (or await ``fail_orphans``). Returns how many rows were
        deleted.
        """
        if self._retention <= 0:
            return 0
        placeholders = ", ".join("?" for _ in self.TERMINAL_STATES)
        cursor = connection.execute(
            f"""
            DELETE FROM jobs
            WHERE state IN ({placeholders})
              AND job_id NOT IN (
                  SELECT job_id FROM jobs
                  WHERE state IN ({placeholders})
                  ORDER BY updated_at DESC
                  LIMIT ?
              )
            """,
            (*self.TERMINAL_STATES, *self.TERMINAL_STATES, self._retention),
        )
        return cursor.rowcount or 0

    def get(self, job_id: str) -> dict[str, Any] | None:
        with self._lock, self._connect() as connection:
            row = connection.execute(
                "SELECT snapshot FROM jobs WHERE job_id = ?", (job_id,)
            ).fetchone()
        if row is None:
            return None
        return json.loads(row[0])

    def list(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock, self._connect() as connection:
            rows = connection.execute(
                "SELECT snapshot FROM jobs ORDER BY updated_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [json.loads(row[0]) for row in rows]

    def fail_orphans(self, message: str) -> int:
        """Mark still-running rows from a previous process as failed.

        The single-slot job manager is in-process state, so a row left
        ``running`` or ``paused`` when this store opens normally belongs to a
        process that is gone. Rows are stamped with their writer's pid, so a
        row owned by a process that is still alive is left untouched — that
        is another live instance, not an orphan (the instance guard refuses
        those at startup; this is the belt to its braces). Returns how many
        rows were reaped.
        """
        with self._lock, self._connect() as connection:
            rows = connection.execute(
                "SELECT job_id, snapshot, owner_pid FROM jobs WHERE state IN ('running', 'paused')"
            ).fetchall()
        reaped = 0
        for job_id, encoded, owner_pid in rows:
            if owner_pid is not None and owner_pid != os.getpid() and process_alive(owner_pid):
                continue
            snapshot = json.loads(encoded)
            snapshot["state"] = "failed"
            snapshot["error"] = message
            self.save(
                job_id,
                str(snapshot.get("requestId") or "-"),
                str(snapshot.get("kind") or "unknown"),
                snapshot,
            )
            reaped += 1
        return reaped
