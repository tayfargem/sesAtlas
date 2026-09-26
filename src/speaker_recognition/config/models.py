"""Compatibility shim: this module now lives in :mod:`sa_app.config.models`."""

from sa_app.config.models import (
    ApiConfig,
    ApplicationConfig,
    BenchmarkConfig,
)

__all__ = [
    "ApiConfig",
    "ApplicationConfig",
    "BenchmarkConfig",
]
