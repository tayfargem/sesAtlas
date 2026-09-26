"""Compatibility shim: this module now lives in :mod:`sa_app.application.benchmark_sources`."""

from sa_app.application.benchmark_sources import (
    write_benchmark_manifest,
)

__all__ = [
    "write_benchmark_manifest",
]
