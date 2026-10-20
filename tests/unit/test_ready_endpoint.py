"""The auth-exempt ``/ready`` endpoint must not leak raw exception text."""

from __future__ import annotations

from fastapi.testclient import TestClient

import sa_app.api.routers.system as system_router
from sa_app.api.app import create_app


def test_ready_does_not_leak_exception_text(demo_config, monkeypatch):
    def failing_services(state):
        raise RuntimeError(
            "sqlite3.OperationalError: database is locked at /home/secret/data/speakers.db"
        )

    monkeypatch.setattr(system_router, "current_services", failing_services)

    with TestClient(create_app(demo_config)) as client:
        response = client.get("/ready")

    assert response.status_code == 503
    body = response.json()
    assert body["status"] == "not_ready"
    assert "/home/secret" not in response.text
    assert "OperationalError" not in response.text
