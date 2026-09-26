"""Compatibility shim: this module now lives in :mod:`sa_core.utils.request_context`."""

from sa_core.utils.request_context import (
    ContextVar,
    request_id_context,
)

__all__ = [
    "ContextVar",
    "request_id_context",
]
