"""Compatibility shim: this module now lives in :mod:`sa_speaker.search`."""

from sa_speaker.search import (
    create_search_backend,
)

__all__ = [
    "create_search_backend",
]
