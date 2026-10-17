"""Shared bearer-token validation for HTTP middleware and websocket routes.

HTTP middleware never runs for websocket connections, so every long-lived
transport has to apply the same check itself. Both paths funnel through
:func:`bearer_authorized` so the comparison semantics (constant-time, tolerant
of non-ASCII input, fail-closed when the token env var is unset) cannot drift.
"""

from __future__ import annotations

import hmac
import os
from typing import Protocol


class _ApiAuthSettings(Protocol):
    """The slice of ``ApiConfig`` the token check depends on.

    Read-only, because the config trees are frozen.
    """

    @property
    def auth_token_env(self) -> str: ...


def bearer_authorized(supplied: str | None, settings: _ApiAuthSettings) -> bool:
    """Return whether ``supplied`` matches the configured bearer token.

    ``hmac.compare_digest`` rejects non-ASCII ``str`` input with a ``TypeError``
    (a malformed ``Authorization`` header must yield 401, not a 500), so both
    sides are compared as UTF-8 bytes. An unset token environment variable
    fails closed: no request is authorized.
    """
    if not supplied:
        return False
    expected = os.environ.get(settings.auth_token_env, "")
    if not expected:
        return False
    return hmac.compare_digest(supplied.encode("utf-8"), expected.encode("utf-8"))


def bearer_from_authorization(header: str | None) -> str | None:
    """Extract the token from an ``Authorization: Bearer <token>`` header."""
    if not header:
        return None
    if header.lower().startswith("bearer "):
        return header[7:].strip() or None
    return header.strip() or None
