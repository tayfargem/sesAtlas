"""Compatibility shim: this module now lives in :mod:`sa_core.utils.model_manifest`."""

from sa_core.utils.model_manifest import (
    ModelUnavailableError,
    Path,
    verify_model_cache,
)

__all__ = [
    "ModelUnavailableError",
    "Path",
    "verify_model_cache",
]
