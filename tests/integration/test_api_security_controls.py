from fastapi.testclient import TestClient

from sa_app.api.app import create_app


def test_cors_and_rate_limit_are_opt_in(demo_config):
    demo_config.api.cors_origins = ["https://console.example"]
    demo_config.api.rate_limit_requests = 2
    demo_config.api.rate_limit_window_seconds = 60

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
    demo_config.api.cors_origins = ["https://console.example"]
    demo_config.api.rate_limit_requests = 1
    demo_config.api.rate_limit_window_seconds = 60

    with TestClient(create_app(demo_config)) as client:
        headers = {"Origin": "https://console.example"}
        assert client.get("/health", headers=headers).status_code == 200
        limited = client.get("/health", headers=headers)
        assert limited.status_code == 429
        assert limited.headers["access-control-allow-origin"] == "https://console.example"
        assert limited.headers["retry-after"]


def test_preflight_is_answered_before_bearer_auth(demo_config, monkeypatch):
    demo_config.api.auth_required = True
    demo_config.api.auth_token_env = "SESATLAS_TEST_TOKEN"
    demo_config.api.cors_origins = ["https://console.example"]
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
    demo_config.api.auth_required = True
    demo_config.api.auth_token_env = "SESATLAS_TEST_TOKEN"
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
