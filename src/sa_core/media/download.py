"""Fetching a single audio stream from a URL, for operator-initiated import.

Backed by ``yt-dlp``, which is an **optional** dependency: it is imported inside
:func:`download_audio_url` so an installation that only imports local files never needs
it, and a deployment that enables URL import without it gets an actionable error naming
the extra to install rather than an ImportError at module import time.

Only a single item is ever fetched. A playlist or album URL is refused explicitly
rather than silently importing one file of many: an unbounded import is both a resource
exhaustion risk and a surprising outcome for an operator who expected one file.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger("sa_core.media.download")

#: Extractors that can only ever yield a collection. yt-dlp reports these as
#: ``extractor_key`` in CamelCase ("YoutubeTab", "YoutubePlaylist") and as ``extractor``
#: in lower colon form ("youtube:tab"), so both spellings are listed and compared
#: case-insensitively. Rejecting them here is what makes the single-item rule
#: enforceable rather than merely intended.
REJECTED_EXTRACTORS = (
    "youtubetab",
    "youtube:tab",
    "youtubeplaylist",
    "youtube:playlist",
    "youtubefavourites",
    "youtube:favourites",
    "playlist",
)

#: Suffix yt-dlp is asked to write. Deliberately a container the analysis path may still
#: need transcoding (AAC in MP4); :class:`~sa_core.audio.AudioTranscoder` normalises it
#: once at import time, so no format decision leaks out of this module.
REQUESTED_SUFFIX = "m4a"


class AudioDownloaderUnavailableError(RuntimeError):
    """URL import is enabled but the downloader dependency is not installed."""


class DownloadRejectedError(ValueError):
    """The URL was refused before any bytes were fetched."""


@dataclass(frozen=True, slots=True)
class DownloadedAudio:
    path: Path
    suggested_name: str
    url: str


def _require_yt_dlp():
    try:
        import yt_dlp
    except ImportError as exc:
        raise AudioDownloaderUnavailableError(
            "URL import is enabled but yt-dlp is not installed. Install the 'url-import' "
            "extra (pip install '.[url-import]') or turn api.import_url_enabled off to "
            "import local files only."
        ) from exc
    return yt_dlp


def download_audio_url(
    url: str,
    destination_dir: Path,
    *,
    max_bytes: int,
    timeout_seconds: float,
    max_duration_seconds: float,
) -> DownloadedAudio:
    """Fetch exactly one audio stream from ``url`` into ``destination_dir``.

    ``url`` is expected to have already passed the SSRF screen in
    :func:`sa_app.audio_import.reject_private_url`; this function enforces the limits
    that only the downloader can enforce (playlist refusal, duration, size).
    """
    yt_dlp = _require_yt_dlp()
    destination_dir = Path(destination_dir)
    destination_dir.mkdir(parents=True, exist_ok=True)
    template = str(destination_dir / "download-%(id)s.%(ext)s")

    def _progress(status: dict) -> None:
        """Abort the transfer as soon as a limit is crossed.

        Checking here rather than after the fact is what stops a multi-gigabyte
        playlist from filling the disk before the size check ever runs.
        """
        if status.get("status") == "downloading":
            total = status.get("total_bytes") or status.get("total_bytes_estimate") or 0
            if total and float(total) > max_bytes:
                raise DownloadRejectedError(
                    f"The download is larger than the {max_bytes}-byte limit."
                )
        if status.get("status") == "finished":
            duration = status.get("duration")
            if duration and float(duration) > max_duration_seconds:
                raise DownloadRejectedError(
                    f"The media is {float(duration):.0f}s, over the "
                    f"{max_duration_seconds:.0f}s import limit."
                )

    options = {
        "format": "bestaudio/best",
        "outtmpl": template,
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "playlist_items": "1",
        "extract_audio": True,
        "postprocessors": [
            {"key": "FFmpegExtractAudio", "preferredcodec": REQUESTED_SUFFIX},
        ],
        "socket_timeout": max(1, int(timeout_seconds)),
        "retries": 1,
        "progress_hooks": [_progress],
        "noprogress": True,
        "consoletitle": False,
    }

    try:
        with yt_dlp.YoutubeDL(options) as downloader:
            info = downloader.extract_info(url, download=True)
            if info is None:
                raise DownloadRejectedError(f"Nothing could be fetched from '{url}'.")
            extractor = str(info.get("extractor_key") or info.get("extractor") or "").casefold()
            if extractor in REJECTED_EXTRACTORS or info.get("_type") == "playlist":
                raise DownloadRejectedError(
                    "That URL is a playlist or channel. Paste a link to a single recording."
                )
            if "entries" in info or info.get("_type") == "multi_video":
                entries = [entry for entry in (info.get("entries") or []) if entry]
                if len(entries) > 1:
                    raise DownloadRejectedError(
                        "That URL is a playlist or collection. Paste a link to a single recording."
                    )
    except DownloadRejectedError:
        raise
    except AudioDownloaderUnavailableError:
        raise
    except Exception as exc:  # noqa: BLE001 - yt-dlp raises many library-specific types
        raise DownloadRejectedError(f"Could not fetch '{url}': {exc}") from exc

    produced = sorted(
        path
        for path in destination_dir.glob("download-*")
        if path.is_file() and path.stat().st_size > 0
    )
    if not produced:
        raise DownloadRejectedError(f"The download produced no audio for '{url}'.")
    chosen = max(produced, key=lambda item: item.stat().st_mtime)
    if chosen.stat().st_size > max_bytes:
        chosen.unlink(missing_ok=True)
        raise DownloadRejectedError(f"The download is larger than the {max_bytes}-byte limit.")
    duration = info.get("duration")
    if duration and float(duration) > max_duration_seconds:
        chosen.unlink(missing_ok=True)
        raise DownloadRejectedError(
            f"The media is {float(duration):.0f}s, over the "
            f"{max_duration_seconds:.0f}s import limit."
        )
    return DownloadedAudio(
        path=chosen,
        suggested_name=str(info.get("title") or chosen.stem),
        url=url,
    )
