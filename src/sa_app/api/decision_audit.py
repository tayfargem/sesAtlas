"""Append-only audit trail for identity decisions.

HTTP audit events (``api.audit``) record that a request happened; they never
say what the system decided, because response bodies are not logged. This
module closes that accountability gap with a durable per-decision record: who
was matched — or verified against — whom, when, with which score and threshold.
Records are JSON lines under ``paths.decision_audit``: append-only, grep-able
and small enough to rotate externally. No audio, embeddings or paths are
stored, matching the privacy posture of the HTTP audit events.
"""

from __future__ import annotations

import json
import logging
import os
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sa_core.utils.request_context import request_id_context

logger = logging.getLogger("sa_app.api.decision_audit")


class DecisionAuditLog:
    """Append-only JSONL decision log; one line per identity decision."""

    #: Bytes read per tail() attempt; widened only when it holds fewer
    #: records than requested.
    _TAIL_BYTES = 256 * 1024

    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.Lock()

    @property
    def path(self) -> Path:
        return self._path

    def record(self, entry: dict[str, Any]) -> None:
        """Append one record; a write failure never fails the decision itself."""
        record = {
            "timestamp": datetime.now(UTC).isoformat(timespec="milliseconds"),
            # "-" is the shared no-request marker, the same one the HTTP audit
            # events and log format use.
            "requestId": request_id_context.get(),
            **entry,
        }
        line = json.dumps(record, ensure_ascii=False, sort_keys=True)
        with self._lock:
            try:
                self._path.parent.mkdir(parents=True, exist_ok=True)
                with self._path.open("a", encoding="utf-8") as handle:
                    handle.write(line + "\n")
            except OSError:
                # The decision is already made and must reach the client; the
                # failed audit write is surfaced here so an operator repairs
                # the path instead of silently losing records.
                logger.exception("decision audit write failed path=%s", self._path)

    def tail(self, limit: int = 50) -> list[dict[str, Any]]:
        """The newest ``limit`` records, newest first; unreadable lines are skipped.

        Reads a bounded tail window and only widens it (doubling) when it held
        fewer records than requested, so a large audit log costs a small read
        instead of a full load into memory.
        """
        try:
            size = self._path.stat().st_size
        except OSError:
            return []
        window = self._TAIL_BYTES
        while True:
            records = self._read_tail_records(window)
            if len(records) >= limit or window >= size:
                return records[:limit]
            window *= 2

    def _read_tail_records(self, window: int) -> list[dict[str, Any]]:
        try:
            with self._path.open("rb") as handle:
                handle.seek(0, os.SEEK_END)
                size = handle.tell()
                start = max(0, size - window)
                handle.seek(start)
                chunk = handle.read().decode("utf-8", errors="replace")
        except OSError:
            return []
        lines = chunk.splitlines()
        if start > 0 and lines:
            # The seek can cut the first line mid-record; drop it.
            lines = lines[1:]
        records: list[dict[str, Any]] = []
        for line in reversed(lines):
            try:
                item = json.loads(line)
            except ValueError:
                continue
            if isinstance(item, dict):
                records.append(item)
        return records


def record_decision(
    audit: DecisionAuditLog | None,
    *,
    operation: str,
    subject: str | None,
    speaker_id: str | None,
    decision: str | None,
    score: float | None,
    threshold: float | None = None,
    metric: str | None = None,
    model_key: str | None = None,
) -> None:
    """Append one identity-decision record; a no-op when auditing is off."""
    if audit is None:
        return
    entry: dict[str, Any] = {
        "operation": operation,
        "subject": subject,
        "speakerId": speaker_id,
        "decision": decision,
    }
    if score is not None:
        entry["score"] = round(float(score), 4)
    if threshold is not None:
        entry["threshold"] = round(float(threshold), 4)
    if metric:
        entry["metric"] = metric
    if model_key:
        entry["modelKey"] = model_key
    audit.record(entry)
