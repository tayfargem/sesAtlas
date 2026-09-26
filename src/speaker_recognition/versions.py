"""Compatibility shim: this module now lives in :mod:`sa_app.versions`."""

from sa_app.versions import (
    ALGORITHM_VERSIONS,
    SCORING_VERSION,
    module_version,
)

__all__ = [
    "ALGORITHM_VERSIONS",
    "SCORING_VERSION",
    "module_version",
]
