"""Compatibility shim: this module now lives in :mod:`sa_core.utils.normalization`."""

from sa_core.utils.normalization import (
    normalize_l2,
    normalize_l2_batch,
)

__all__ = [
    "normalize_l2",
    "normalize_l2_batch",
]
