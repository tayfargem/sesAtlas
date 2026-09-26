"""Compatibility shim: this module now lives in :mod:`sa_app.api.analysis`."""

from sa_app.api.analysis import (
    ANALYSIS_METRICS,
    ANALYSIS_OPERATIONS,
    AUDIO_SUFFIXES,
    DataSourceRegistry,
    batch_worker_operation,
    resolve_batch_entries,
    validate_json_batch,
)

__all__ = [
    "ANALYSIS_METRICS",
    "ANALYSIS_OPERATIONS",
    "AUDIO_SUFFIXES",
    "DataSourceRegistry",
    "batch_worker_operation",
    "resolve_batch_entries",
    "validate_json_batch",
]
