"""Compatibility shim: this module now lives in :mod:`sa_core.utils.speaker_ids`."""

from sa_core.utils.speaker_ids import (
    Callable,
    generate_unique_speaker_id,
    recording_persona_ids,
    slugify_speaker_name,
    uuid4,
)

__all__ = [
    "Callable",
    "generate_unique_speaker_id",
    "recording_persona_ids",
    "slugify_speaker_name",
    "uuid4",
]
