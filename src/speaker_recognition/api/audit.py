"""Structured, privacy-conscious API audit events."""

from __future__ import annotations

import json
import logging
from typing import Any

logger = logging.getLogger("speaker_recognition.audit")


def emit_audit_event(
    *,
    event: str,
    request_id: str,
    method: str,
    path: str,
    status_code: int,
    duration_ms: float,
    job_id: str | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    """Emit one JSON audit record without logging bodies, paths, or credentials."""
    payload: dict[str, Any] = {
        "event": event,
        "requestId": request_id,
        "method": method,
        "path": path,
        "statusCode": status_code,
        "durationMs": round(duration_ms, 1),
    }
    if job_id:
        payload["jobId"] = job_id
    if details:
        payload["details"] = details
    logger.info(json.dumps(payload, ensure_ascii=False, sort_keys=True))
