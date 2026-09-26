"""Compatibility shim: this module now lives in :mod:`sa_speaker.persistence.database`."""

from sa_speaker.persistence.database import (
    SCHEMA,
    Database,
)

__all__ = [
    "Database",
    "SCHEMA",
]
