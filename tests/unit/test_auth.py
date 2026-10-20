"""Unit tests for the shared bearer-token check.

The HTTP integration tests cannot send non-ASCII header values (httpx refuses
them), but raw clients can put arbitrary bytes on the wire and Starlette
decodes headers as latin-1, so the check itself must tolerate them.
"""

from types import SimpleNamespace

from config_factory import updated

from sa_app.api.auth import bearer_authorized, bearer_from_authorization


def _settings() -> SimpleNamespace:
    return SimpleNamespace(auth_token_env="SESATLAS_TEST_TOKEN")


def test_bearer_authorized_matches_the_configured_token(monkeypatch):
    monkeypatch.setenv("SESATLAS_TEST_TOKEN", "secret-value")
    assert bearer_authorized("secret-value", _settings()) is True
    assert bearer_authorized("wrong-value", _settings()) is False


def test_bearer_authorized_tolerates_non_ascii_input(monkeypatch):
    """hmac.compare_digest raises TypeError on non-ASCII str input; the check
    must answer False instead of crashing into a 500."""
    monkeypatch.setenv("SESATLAS_TEST_TOKEN", "secret-value")
    assert bearer_authorized("tökens-ünïcode", _settings()) is False


def test_bearer_authorized_fails_closed(monkeypatch):
    # No token configured, no token supplied: nothing is authorized.
    monkeypatch.delenv("SESATLAS_TEST_TOKEN", raising=False)
    assert bearer_authorized("anything", _settings()) is False
    monkeypatch.setenv("SESATLAS_TEST_TOKEN", "secret-value")
    assert bearer_authorized(None, _settings()) is False
    assert bearer_authorized("", _settings()) is False


def test_bearer_from_authorization_extracts_the_token():
    assert bearer_from_authorization("Bearer abc") == "abc"
    assert bearer_from_authorization("Bearer  spaced  ") == "spaced"
    assert bearer_from_authorization("") is None
    assert bearer_from_authorization(None) is None
    assert bearer_from_authorization("Basic abc") == "Basic abc"


def test_failed_auth_is_rate_limited(demo_config, monkeypatch):
    """The rate limiter must wrap the auth middleware.

    Starlette runs the last-registered middleware outermost. Auth used to be
    registered after (outside) the limiter, so every 401 short-circuited
    before the limiter ran and token guessing was never throttled — the exact
    opposite of what the hardened, auth-plus-rate-limit profile promises.
    """
    from fastapi.testclient import TestClient

    from sa_app.api.app import create_app

    monkeypatch.setenv("SESATLAS_API_TOKEN", "secret-token")
    demo_config = updated(
        demo_config,
        api={"auth_required": True, "rate_limit_requests": 3, "rate_limit_window_seconds": 60.0},
    )
    with TestClient(create_app(demo_config)) as client:
        statuses = [
            client.get("/v1/jobs/active", headers={"Authorization": "Bearer wrong"}).status_code
            for _ in range(5)
        ]

    assert statuses == [401, 401, 401, 429, 429]


def test_bearer_auth_exempts_the_browser_ui_and_keeps_the_api_protected(demo_config, monkeypatch):
    """The server-rendered UI is opened in a browser, which cannot send an
    Authorization header; only the JSON API is token-protected. This is the
    documented UI auth model (trusted network boundary), not an accident."""
    from fastapi.testclient import TestClient

    from sa_app.api.app import create_app

    monkeypatch.setenv("SESATLAS_TEST_TOKEN", "secret-value")
    demo_config = updated(
        demo_config, api={"auth_required": True, "auth_token_env": "SESATLAS_TEST_TOKEN"}
    )
    with TestClient(create_app(demo_config)) as client:
        assert client.get("/", follow_redirects=False).status_code in (307, 303)
        assert client.get("/ui/workspace").status_code == 200
        assert client.get("/ui/assets/app.css").status_code == 200
        assert client.get("/v1/jobs/active").status_code == 401
        assert (
            client.get(
                "/v1/jobs/active", headers={"Authorization": "Bearer secret-value"}
            ).status_code
            == 200
        )
