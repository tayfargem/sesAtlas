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


def speaker_id_from_folder(folder_name: str, pattern: re.Pattern[str] | None) -> str | None:
    """The speaker id a folder name yields, or ``None`` when it is skipped.

    Without a pattern the folder name *is* the id. With one, the first capture
    group is the id and a name that does not match — or whose group is empty —
    is skipped rather than enrolled under a blank key. This logic existed as
    three hand-rolled copies (batch, owner and the data-source registry) that
    had already drifted on the empty-group case.
    """
    if pattern is None:
        return folder_name or None
    match = pattern.match(folder_name)
    if match is None:
        return None
    return (match.group(1) or "").strip() or None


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


def recording_persona_ids(
    recording_id: str,
    count: int,
    suffix: str = "_s",
) -> list[str]:
    """Return deterministic registration ids for ``count`` speakers of a recording.

    A single speaker keeps the plain recording id (``544111``); several get
    the ``s1``, ``s2`` ... sequence ordered by speech duration
    (``544111_s1``). Callers must still verify each id is free or owned by
    the recording and fall back to a unique suffix on collision.
    """
    if count <= 1:
        return [recording_id]
    return [f"{recording_id}{suffix}{index}" for index in range(1, count + 1)]
