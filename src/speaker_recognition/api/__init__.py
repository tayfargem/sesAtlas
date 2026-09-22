"""API package.

``app`` and ``create_app`` are resolved lazily so that importing this package
does not construct the FastAPI application. The isolated inference worker
(``speaker_recognition.api.inference_worker``) imports this package; building the
app at import time would load configuration and pull in presentation concerns the
worker must never see.
"""

from __future__ import annotations

import importlib
from typing import Any

_LAZY: dict[str, str] = {
    "app": "speaker_recognition.api.app",
    "create_app": "speaker_recognition.api.app",
}

__all__ = ["app", "create_app"]


def __getattr__(name: str) -> Any:
    module_name = _LAZY.get(name)
    if module_name is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module = importlib.import_module(module_name)
    value = getattr(module, name)
    globals()[name] = value
    return value
