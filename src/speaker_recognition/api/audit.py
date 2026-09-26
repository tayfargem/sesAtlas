"""Compatibility shim: this module now lives in :mod:`sa_app.api.audit`."""

from sa_app.api.audit import (
    emit_audit_event,
    logger,
)

__all__ = [
    "emit_audit_event",
    "logger",
]
