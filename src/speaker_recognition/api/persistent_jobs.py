"""Compatibility shim: this module now lives in :mod:`sa_app.api.persistent_jobs`."""

from sa_app.api.persistent_jobs import (
    JobStore,
)

__all__ = [
    "JobStore",
]
