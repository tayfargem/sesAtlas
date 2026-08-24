"""Helpers for creating unique, human-friendly speaker identity keys.

Display names are free-form labels and may repeat; the ``external_id`` is the
unique catalog key. These helpers derive a slug from a display name and make
it unique against the repository so two people with the same name can coexist.
"""

import re
import unicodedata
from collections.abc import Callable
from uuid import uuid4

_SLUG_MAX_LENGTH = 40
_SUFFIX_LENGTH = 4
_CLEANUP = re.compile(r"[^a-z0-9]+")
_COLLAPSE = re.compile(r"-{2,}")

_TRANSLITERATION = str.maketrans(
    {
        "ç": "c",
        "Ç": "c",
        "ğ": "g",
        "Ğ": "g",
        "ı": "i",
        "I": "i",
        "İ": "i",
        "ö": "o",
        "Ö": "o",
        "ş": "s",
        "Ş": "s",
        "ü": "u",
        "Ü": "u",
    }
)


def slugify_speaker_name(name: str) -> str:
    """Turn a display name into a lowercase ASCII slug (``'Ali Kaya' -> 'ali-kaya'``)."""
    normalized = unicodedata.normalize("NFKD", name.translate(_TRANSLITERATION))
    ascii_only = normalized.encode("ascii", "ignore").decode("ascii").lower()
    cleaned = _COLLAPSE.sub("-", _CLEANUP.sub("-", ascii_only)).strip("-")
    return cleaned[:_SLUG_MAX_LENGTH].strip("-")


def generate_unique_speaker_id(
    display_name: str,
    exists: Callable[[str], bool],
    *,
    rng: Callable[[], str] | None = None,
) -> str:
    """Generate a unique external id from a display name (``ali-kaya-1a2b``).

    Retries with fresh random suffixes until the repository reports the id as
    unused; falls back to an incrementing counter if collisions persist.
    """
    base = slugify_speaker_name(display_name) or "speaker"
    suffix = rng() if rng is not None else uuid4().hex[:_SUFFIX_LENGTH]
    candidate = f"{base}-{suffix[:_SUFFIX_LENGTH]}"
    attempts = 0
    while exists(candidate):
        attempts += 1
        if attempts > 32:
            candidate = f"{base}-{attempts:04d}"
            while exists(candidate):
                attempts += 1
                candidate = f"{base}-{attempts:04d}"
            break
        suffix = rng() if rng is not None else uuid4().hex[:_SUFFIX_LENGTH]
        candidate = f"{base}-{suffix[:_SUFFIX_LENGTH]}"
    return candidate
