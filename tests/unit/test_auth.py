"""Unit tests for the shared bearer-token check.

The HTTP integration tests cannot send non-ASCII header values (httpx refuses
them), but raw clients can put arbitrary bytes on the wire and Starlette
decodes headers as latin-1, so the check itself must tolerate them.
"""

from types import SimpleNamespace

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
