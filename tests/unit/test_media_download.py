"""Unit tests for the optional URL downloader.

The downloader is a thin, well-guarded wrapper around ``yt-dlp``. These tests pin the
parts that are ours -- the limits, the playlist refusal and the actionable error when
the optional dependency is missing -- by injecting a fake ``yt_dlp`` module, so they
never touch the network and pass whether or not the real extra is installed.
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from sa_core.media.download import (
    AudioDownloaderUnavailableError,
    DownloadRejectedError,
    download_audio_url,
)


class _FakeYTDLP:
    """Records the options the downloader built, so the tests can assert on them."""

    last_options: dict | None = None
    behaviour: object = None


@pytest.fixture
def fake_ytdlp(monkeypatch: pytest.MonkeyPatch):
    """Install a fake ``yt_dlp`` module and return its recorder."""
    _FakeYTDLP.last_options = None
    _FakeYTDLP.behaviour = {"id": "abc", "title": "Konusma", "extractor_key": "Youtube"}

    class _YoutubeDL:
        def __init__(self, options):
            self.options = options
            _FakeYTDLP.last_options = options

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def extract_info(self, url, download=True):
            behaviour = _FakeYTDLP.behaviour
            return behaviour(self, url) if callable(behaviour) else behaviour

    module = SimpleNamespace(YoutubeDL=_YoutubeDL, version=SimpleNamespace(__version__="0"))
    module.__dict__["__name__"] = "yt_dlp"
    monkeypatch.setitem(sys.modules, "yt_dlp", module)
    return _FakeYTDLP


def _write_audio(directory: Path) -> Path:
    produced = directory / "download-abc.m4a"
    produced.write_bytes(b"\x00\x00\x00\x20ftypM4A payload")
    return produced


def test_a_missing_optional_dependency_is_actionable(monkeypatch: pytest.MonkeyPatch) -> None:
    """A deployment without the extra must be told how to fix it, not get ImportError."""
    import builtins

    real_import = builtins.__import__

    def _no_yt_dlp(name, *args, **kwargs):
        if name == "yt_dlp":
            raise ImportError("No module named 'yt_dlp'")
        return real_import(name, *args, **kwargs)

    monkeypatch.delitem(sys.modules, "yt_dlp", raising=False)
    monkeypatch.setattr(builtins, "__import__", _no_yt_dlp)

    with pytest.raises(AudioDownloaderUnavailableError) as caught:
        download_audio_url(
            "https://example.com/a.mp3",
            Path("/tmp"),
            max_bytes=1000,
            timeout_seconds=5,
            max_duration_seconds=10,
        )
    assert "url-import" in str(caught.value)
    assert "import_url_enabled" in str(caught.value)


def test_a_single_download_is_returned_with_its_title(fake_ytdlp, tmp_path: Path) -> None:
    def _behaviour(downloader, url: str):
        _write_audio(tmp_path)
        return {"id": "abc", "title": "Konusma 12", "extractor_key": "Youtube"}

    fake_ytdlp.behaviour = _behaviour
    result = download_audio_url(
        "https://youtu.be/abc",
        tmp_path,
        max_bytes=10_000,
        timeout_seconds=5,
        max_duration_seconds=60,
    )
    assert result.path.name == "download-abc.m4a"
    assert result.suggested_name == "Konusma 12"


def test_playlists_are_refused(fake_ytdlp, tmp_path: Path) -> None:
    """One paste must import one recording; a channel URL must not fan out."""

    def _behaviour(downloader, url: str):
        return {
            "_type": "playlist",
            "extractor_key": "YoutubeTab",
            "entries": [{"id": "a"}, {"id": "b"}],
        }

    fake_ytdlp.behaviour = _behaviour
    with pytest.raises(DownloadRejectedError, match="playlist"):
        download_audio_url(
            "https://youtube.com/playlist?list=x",
            tmp_path,
            max_bytes=10_000,
            timeout_seconds=5,
            max_duration_seconds=60,
        )


def test_a_playlist_tab_url_is_refused(fake_ytdlp, tmp_path: Path) -> None:
    fake_ytdlp.behaviour = {
        "extractor_key": "YoutubeTab",
        "id": "channel",
    }
    with pytest.raises(DownloadRejectedError, match="playlist"):
        download_audio_url(
            "https://youtube.com/@channel",
            tmp_path,
            max_bytes=10_000,
            timeout_seconds=5,
            max_duration_seconds=60,
        )


def test_an_over_long_download_is_refused_and_leaves_nothing(fake_ytdlp, tmp_path: Path) -> None:
    def _behaviour(downloader, url: str):
        _write_audio(tmp_path)
        return {"id": "abc", "title": "Uzun", "extractor_key": "Youtube", "duration": 900.0}

    fake_ytdlp.behaviour = _behaviour
    with pytest.raises(DownloadRejectedError, match="over the"):
        download_audio_url(
            "https://youtu.be/abc",
            tmp_path,
            max_bytes=10_000,
            timeout_seconds=5,
            max_duration_seconds=60,
        )
    assert not list(tmp_path.glob("download-*"))


def test_an_oversized_result_is_refused_and_removed(fake_ytdlp, tmp_path: Path) -> None:
    def _behaviour(downloader, url: str):
        (tmp_path / "download-abc.m4a").write_bytes(b"x" * 5000)
        return {"id": "abc", "title": "Buyuk", "extractor_key": "Youtube"}

    fake_ytdlp.behaviour = _behaviour
    with pytest.raises(DownloadRejectedError, match="larger"):
        download_audio_url(
            "https://youtu.be/abc",
            tmp_path,
            max_bytes=100,
            timeout_seconds=5,
            max_duration_seconds=60,
        )
    assert not list(tmp_path.glob("download-*"))


def test_the_size_limit_aborts_mid_transfer(fake_ytdlp, tmp_path: Path) -> None:
    """The progress hook is what stops a huge transfer before it finishes."""
    fake_ytdlp.behaviour = {"id": "abc", "title": "x", "extractor_key": "Youtube"}

    def _behaviour(downloader, url: str):
        hook = downloader.options["progress_hooks"][0]
        with pytest.raises(DownloadRejectedError, match="larger"):
            hook({"status": "downloading", "total_bytes": 10_000_000})
        return {"id": "abc", "title": "x", "extractor_key": "Youtube"}

    fake_ytdlp.behaviour = _behaviour
    with pytest.raises(DownloadRejectedError):
        download_audio_url(
            "https://youtu.be/abc",
            tmp_path,
            max_bytes=1000,
            timeout_seconds=5,
            max_duration_seconds=60,
        )


def test_a_download_that_produces_nothing_is_refused(fake_ytdlp, tmp_path: Path) -> None:
    fake_ytdlp.behaviour = {"id": "abc", "title": "x", "extractor_key": "Youtube"}
    with pytest.raises(DownloadRejectedError, match="no audio"):
        download_audio_url(
            "https://youtu.be/abc",
            tmp_path,
            max_bytes=10_000,
            timeout_seconds=5,
            max_duration_seconds=60,
        )


def test_the_extractor_is_told_to_take_one_item(fake_ytdlp, tmp_path: Path) -> None:
    """noplaylist/playlist_items are the options that enforce single-item import."""
    fake_ytdlp.behaviour = {"id": "abc", "title": "x", "extractor_key": "Youtube"}
    _write_audio(tmp_path)
    download_audio_url(
        "https://youtu.be/abc",
        tmp_path,
        max_bytes=10_000,
        timeout_seconds=5,
        max_duration_seconds=60,
    )
    options = fake_ytdlp.last_options
    assert options["noplaylist"] is True
    assert options["playlist_items"] == "1"
    assert options["socket_timeout"] == 5


def test_a_playlist_that_reports_a_single_entry_is_still_refused(
    fake_ytdlp, tmp_path: Path
) -> None:
    """A playlist URL with one video is still a playlist URL, not a recording."""
    fake_ytdlp.behaviour = {
        "_type": "playlist",
        "extractor_key": "YoutubeTab",
        "entries": [{"id": "a", "title": "Tek"}],
    }
    with pytest.raises(DownloadRejectedError, match="playlist"):
        download_audio_url(
            "https://youtube.com/playlist?list=x",
            tmp_path,
            max_bytes=10_000,
            timeout_seconds=5,
            max_duration_seconds=60,
        )


def test_an_extractor_failure_becomes_a_rejection(fake_ytdlp, tmp_path: Path) -> None:
    def _behaviour(downloader, url: str):
        raise RuntimeError("Video unavailable")

    fake_ytdlp.behaviour = _behaviour
    with pytest.raises(DownloadRejectedError, match="Could not fetch"):
        download_audio_url(
            "https://youtu.be/abc",
            tmp_path,
            max_bytes=10_000,
            timeout_seconds=5,
            max_duration_seconds=60,
        )
