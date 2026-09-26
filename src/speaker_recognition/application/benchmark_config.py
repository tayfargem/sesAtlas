"""Compatibility shim: this module now lives in :mod:`sa_app.application.benchmark_config`."""

from sa_app.application.benchmark_config import (
    ApplicationConfig,
    apply_benchmark_overrides,
)

__all__ = [
    "ApplicationConfig",
    "apply_benchmark_overrides",
]
