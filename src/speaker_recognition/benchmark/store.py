"""Compatibility shim: this module now lives in :mod:`sa_app.benchmark.store`."""

from sa_app.benchmark.store import (
    ApplicationConfig,
    delete_benchmark_run,
    list_benchmark_runs,
    load_benchmark_run,
    restore_benchmark_run,
    save_benchmark_run,
)

__all__ = [
    "ApplicationConfig",
    "delete_benchmark_run",
    "list_benchmark_runs",
    "load_benchmark_run",
    "restore_benchmark_run",
    "save_benchmark_run",
]
