"""Compatibility shim: this module now lives in :mod:`sa_app.benchmark.__init__`."""

from sa_app.benchmark import (
    delete_benchmark_run,
    list_benchmark_runs,
    load_benchmark_run,
    restore_benchmark_run,
    run_emotion_benchmark,
    save_benchmark_run,
)

__all__ = [
    "delete_benchmark_run",
    "list_benchmark_runs",
    "load_benchmark_run",
    "restore_benchmark_run",
    "run_emotion_benchmark",
    "save_benchmark_run",
]
