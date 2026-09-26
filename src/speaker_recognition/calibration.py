"""Compatibility shim: this module now lives in :mod:`sa_speaker.calibration`."""

from sa_speaker.calibration import (
    SCORING_VERSION,
    SearchIndexMismatchError,
    SpeakerSettings,
    apply_calibration,
    calibration_fingerprint,
    calibration_scope,
)

__all__ = [
    "SCORING_VERSION",
    "SearchIndexMismatchError",
    "SpeakerSettings",
    "apply_calibration",
    "calibration_fingerprint",
    "calibration_scope",
]
