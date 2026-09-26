"""Compatibility shim: this module now lives in :mod:`sa_core.audio.g711`."""

from sa_core.audio.g711 import (
    alaw2lin,
    lin2alaw,
    lin2ulaw,
    ulaw2lin,
)

__all__ = [
    "alaw2lin",
    "lin2alaw",
    "lin2ulaw",
    "ulaw2lin",
]
