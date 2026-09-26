"""Compatibility shim: this module now lives in :mod:`sa_app.benchmark.comparison`."""

from sa_app.benchmark.comparison import (
    ApplicationConfig,
    compare_models,
    create_services,
)

__all__ = [
    "ApplicationConfig",
    "compare_models",
    "create_services",
]
