"""The shared audio-file walk that replaced four hand-rolled ``rglob`` loops.

The suffix set decides what the enrollment scanner, the source registry and the
import staging all consider audio, so one definition means a newly supported
container reaches them together.
"""

from __future__ import annotations

from pathlib import Path

from sa_core.audio import AUDIO_SUFFIXES, iter_audio_files


def test_iter_audio_files_walks_recursively_sorted_and_resolved(tmp_path: Path) -> None:
    (tmp_path / "alice" / "deep").mkdir(parents=True)
    (tmp_path / "bob").mkdir()
    for name in (
        "bob/b2.wav",
        "alice/a1.wav",
        "alice/deep/a2.flac",
        "alice/readme.txt",
        "alice/no-ext",
    ):
        (tmp_path / name).write_bytes(b"x")

    found = iter_audio_files(tmp_path)

    assert [item.name for item in found] == ["a1.wav", "a2.flac", "b2.wav"]
    assert all(item.is_absolute() for item in found)


def test_iter_audio_files_matches_suffix_case_insensitively(tmp_path: Path) -> None:
    (tmp_path / "upper.WAV").write_bytes(b"x")
    (tmp_path / "lower.mp3").write_bytes(b"x")

    assert {item.name for item in iter_audio_files(tmp_path)} == {"upper.WAV", "lower.mp3"}


def test_the_suffix_set_covers_the_import_staging_containers() -> None:
    """The import transcoder targets FLAC, so it must be recognised as audio."""
    expected = {".aif", ".aiff", ".flac", ".m4a", ".mp3", ".ogg", ".opus", ".wav"}
    assert expected == AUDIO_SUFFIXES
