"""Compatibility shim: this module now lives in :mod:`sa_app.api.local_path_picker`."""

from sa_app.api.local_path_picker import (
    select_local_path,
)

__all__ = [
    "select_local_path",
]
