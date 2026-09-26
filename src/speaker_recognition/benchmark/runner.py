"""Compatibility shim: this module now lives in :mod:`sa_app.benchmark.runner`."""

from sa_app.benchmark.runner import (
    FAILED_FILES_LIMIT,
    ApplicationServices,
    AudioSkippedError,
    InvalidAudioError,
    NoSpeechDetectedError,
    ProgressCallback,
    equal_error_rate,
    latency_percentiles,
    run_benchmark,
    run_scaling_benchmark,
    verification_rates,
)

__all__ = [
    "ApplicationServices",
    "AudioSkippedError",
    "FAILED_FILES_LIMIT",
    "InvalidAudioError",
    "NoSpeechDetectedError",
    "ProgressCallback",
    "equal_error_rate",
    "latency_percentiles",
    "run_benchmark",
    "run_scaling_benchmark",
    "verification_rates",
]
