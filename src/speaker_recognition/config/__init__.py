"""Compatibility shim: this module now lives in :mod:`sa_app.config.__init__`."""

from sa_app.config import (
    ApplicationConfig,
    load_config,
    save_local_config,
)

__all__ = [
    "ApplicationConfig",
    "load_config",
    "save_local_config",
]
