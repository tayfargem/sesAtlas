"""Compatibility shim: this module now lives in :mod:`sa_app.api.serializers`."""

from sa_app.api.serializers import (
    processing_payload,
    serialize,
    serialize_reference,
    to_camel,
    transcription_payload,
)

__all__ = [
    "processing_payload",
    "serialize",
    "serialize_reference",
    "to_camel",
    "transcription_payload",
]
