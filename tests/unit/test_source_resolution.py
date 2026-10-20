from pathlib import Path

import pytest

from sa_app.application.source_resolution import (
    SourceExpiredError,
    SourcePathError,
    resolve_process_source,
)


class Playback:
    def __init__(self, root: Path):
        self.root = root

    def resolve(self, token: str) -> Path:
        if token != "valid":
            raise KeyError(token)
        return self.root


class Sources:
    def __init__(self, items):
        self.items = items

    def list(self):
        return self.items


def test_source_resolution_accepts_registered_folder_path(tmp_path):
    audio = tmp_path / "source" / "a.wav"
    audio.parent.mkdir()
    audio.write_bytes(b"audio")

    result = resolve_process_source(
        {"path": str(audio)},
        playback=Playback(tmp_path),
        data_sources=Sources([{"sourceType": "folder", "path": str(tmp_path / "source")}]),
        enrollment_root=tmp_path / "enrollment",
        allowed_data_roots=[tmp_path],
    )

    assert result == audio.resolve()


def test_source_resolution_rejects_disabled_folder_source(tmp_path):
    audio = tmp_path / "source" / "a.wav"
    audio.parent.mkdir()
    audio.write_bytes(b"audio")

    with pytest.raises(SourcePathError):
        resolve_process_source(
            {"path": str(audio)},
            playback=Playback(tmp_path),
            data_sources=Sources(
                [
                    {
                        "sourceType": "folder",
                        "path": str(tmp_path / "source"),
                        "enabled": False,
                    }
                ]
            ),
            enrollment_root=tmp_path / "enrollment",
            allowed_data_roots=[tmp_path],
        )


def test_source_resolution_rejects_expired_token_and_path_escape(tmp_path):
    root = tmp_path / "retained"
    root.mkdir()
    with pytest.raises(SourceExpiredError):
        resolve_process_source(
            {"token": "expired"},
            playback=Playback(root),
            data_sources=Sources([]),
            enrollment_root=tmp_path / "enrollment",
            allowed_data_roots=[tmp_path],
        )
    with pytest.raises(SourcePathError):
        resolve_process_source(
            {"token": "valid", "path": "../outside.wav"},
            playback=Playback(root),
            data_sources=Sources([]),
            enrollment_root=tmp_path / "enrollment",
            allowed_data_roots=[tmp_path],
        )
