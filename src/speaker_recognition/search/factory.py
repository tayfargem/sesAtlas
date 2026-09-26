"""Compatibility shim: this module now lives in :mod:`sa_speaker.search.factory`."""

from sa_speaker.search.factory import (
    SpeakerRepository,
    SpeakerSettings,
    create_search_backend,
)

__all__ = [
    "SpeakerRepository",
    "SpeakerSettings",
    "create_search_backend",
]
