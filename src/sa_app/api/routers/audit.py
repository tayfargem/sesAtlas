"""Audit routes: reading the durable identity-decision trail."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Request

router = APIRouter()


@router.get("/v1/audit/decisions")
def decision_audit_records(
    request: Request,
    limit: int = Query(50, ge=1, le=1000),
):
    """The newest identity-decision records, newest first.

    Serves the durable audit trail written by the verify, identify and process
    endpoints (``paths.decision_audit``). Empty when ``api.decision_audit`` is
    off — the trail is a local compliance artifact, so reading it stays behind
    the same API authentication as everything else.
    """
    state = request.app.state.service_state
    audit = request.app.state.decision_audit
    if not state.config.api.decision_audit:
        return {"decisions": []}
    if audit is None:
        raise HTTPException(status_code=503, detail="Decision audit is not available")
    return {"decisions": audit.tail(limit)}
