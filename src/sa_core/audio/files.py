"""Recognising audio files on disk, shared by every package that walks a library.

The suffix set and the recursive walk existed as four copies (the three
enrollment folder layouts and the data-source registry), each with its own
``rglob`` loop. One definition keeps "what counts as an audio file" answerable
in one place — adding a container here reaches the enrollment scanner, the
source registry and the import staging at once.
"""

from __future__ import annotations

from pathlib import Path

#: Containers every reader in the project can decode. Kept as the single
#: definition so a newly supported container reaches the enrollment scanner,
#: the data-source registry and the import staging together.
AUDIO_SUFFIXES = frozenset({".aif", ".aiff", ".flac", ".m4a", ".mp3", ".ogg", ".opus", ".wav"})


def iter_audio_files(directory: str | Path) -> list[Path]:
    """Every audio file under ``directory``, recursively, sorted and resolved.

    Sorted so a batch enrollment and a source listing present the same files in
    the same order on every run, and resolved because the enrollment paths are
    persisted and later compared by identity.
    """
    root = Path(directory)
    return sorted(
        path.resolve()
        for path in root.rglob("*")
        if path.is_file() and path.suffix.lower() in AUDIO_SUFFIXES
    )
