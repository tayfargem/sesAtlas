import pytest
from fastapi.testclient import TestClient

from sa_app.api.app import create_app
from sa_app.config.assembly import overlay_config


def test_cors_and_rate_limit_are_opt_in(demo_config):
    demo_config = overlay_config(
        demo_config,
        api={
            "cors_origins": ["https://console.example"],
            "rate_limit_requests": 2,
            "rate_limit_window_seconds": 60,
        },
    )

    with TestClient(create_app(demo_config)) as client:
        preflight = client.options(
            "/health",
            headers={
                "Origin": "https://console.example",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert preflight.headers["access-control-allow-origin"] == "https://console.example"
        assert client.get("/health").status_code == 200
        assert client.get("/health").status_code == 200
        limited = client.get("/health")
        assert limited.status_code == 429
        assert limited.headers["retry-after"]


def test_rate_limit_rejection_keeps_cors_headers(demo_config):
    demo_config = overlay_config(
        demo_config,
        api={
            "cors_origins": ["https://console.example"],
            "rate_limit_requests": 1,
            "rate_limit_window_seconds": 60,
        },
    )

    with TestClient(create_app(demo_config)) as client:
        headers = {"Origin": "https://console.example"}
        assert client.get("/health", headers=headers).status_code == 200
        limited = client.get("/health", headers=headers)
        assert limited.status_code == 429
        assert limited.headers["access-control-allow-origin"] == "https://console.example"
        assert limited.headers["retry-after"]


def test_preflight_is_answered_before_bearer_auth(demo_config, monkeypatch):
    demo_config = overlay_config(
        demo_config,
        api={
            "auth_required": True,
            "auth_token_env": "SESATLAS_TEST_TOKEN",
            "cors_origins": ["https://console.example"],
        },
    )
    monkeypatch.setenv("SESATLAS_TEST_TOKEN", "secret-value")

    with TestClient(create_app(demo_config)) as client:
        preflight = client.options(
            "/v1/jobs/active",
            headers={
                "Origin": "https://console.example",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert preflight.status_code == 200
        assert preflight.headers["access-control-allow-origin"] == "https://console.example"


def test_bearer_auth_is_opt_in_and_keeps_health_public(demo_config, monkeypatch):
    demo_config = overlay_config(
        demo_config, api={"auth_required": True, "auth_token_env": "SESATLAS_TEST_TOKEN"}
    )
    monkeypatch.setenv("SESATLAS_TEST_TOKEN", "secret-value")

    with TestClient(create_app(demo_config)) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/v1/jobs/active").status_code == 401
        assert (
            client.get("/v1/jobs/active", headers={"Authorization": "Bearer wrong"}).status_code
            == 401
        )
        assert (
            client.get(
                "/v1/jobs/active", headers={"Authorization": "Bearer secret-value"}
            ).status_code
            == 200
        )

    with TestClient(create_app(demo_config)) as client:
        for _ in range(5):
            assert client.get("/health").status_code == 200
        response = client.get("/health", headers={"Origin": "https://other.example"})
        assert "access-control-allow-origin" not in response.headers


def test_request_id_header_is_sanitized(demo_config):
    """A client-controlled X-Request-ID is echoed into logs and audit events,
    so control characters and oversized values must be replaced, not passed
    through (log forging)."""
    from uuid import UUID

    with TestClient(create_app(demo_config)) as client:
        forged = "x" * 100 + " forged value"
        response = client.get("/health", headers={"X-Request-ID": forged})
        echoed = response.headers["x-request-id"]
        assert echoed != forged
        UUID(echoed)  # an opaque generated id, not the client's payload

        valid = "operator-correlation-42"
        assert (
            client.get("/health", headers={"X-Request-ID": valid}).headers["x-request-id"] == valid
        )


def test_websocket_stream_requires_a_token_when_auth_enabled(demo_config, monkeypatch):
    """HTTP middleware never runs for websockets, so /v1/stream applies the
    bearer policy itself: header or ?token= query parameter."""
    demo_config = overlay_config(
        demo_config, api={"auth_required": True, "auth_token_env": "SESATLAS_TEST_TOKEN"}
    )
    monkeypatch.setenv("SESATLAS_TEST_TOKEN", "secret-value")

    with TestClient(create_app(demo_config)) as client:
        with client.websocket_connect("/v1/stream") as socket:
            rejection = socket.receive_json()
            assert rejection["type"] == "error"
            assert rejection["error"] == "UNAUTHORIZED"

        with client.websocket_connect("/v1/stream?token=secret-value") as socket:
            assert socket.receive_json()["type"] == "ready"

        with client.websocket_connect(
            "/v1/stream", headers={"Authorization": "Bearer secret-value"}
        ) as socket:
            assert socket.receive_json()["type"] == "ready"


def test_websocket_stream_applies_the_rate_limit(demo_config):
    demo_config = overlay_config(
        demo_config, api={"rate_limit_requests": 1, "rate_limit_window_seconds": 60}
    )

    with TestClient(create_app(demo_config)) as client:
        with client.websocket_connect("/v1/stream") as socket:
            assert socket.receive_json()["type"] == "ready"
        with client.websocket_connect("/v1/stream") as socket:
            rejection = socket.receive_json()
            assert rejection["type"] == "error"
            assert rejection["error"] == "RATE_LIMITED"
            assert rejection["retryAfterSeconds"] >= 1


def test_create_app_refuses_to_start_against_a_live_instance(demo_config):
    """The single-process architecture is enforced, not just documented: a
    second API process against the same data directory would reap the live
    instance's running jobs."""
    import json
    import subprocess
    import sys

    worker = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        claim = demo_config.paths.database.with_name("api-instance.json")
        claim.parent.mkdir(parents=True, exist_ok=True)
        claim.write_text(json.dumps({"pid": worker.pid}))
        with pytest.raises(RuntimeError, match="single-process"):
            create_app(demo_config)
    finally:
        worker.kill()
        worker.wait()
