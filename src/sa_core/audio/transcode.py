"""Normalising imported audio to a container libsndfile can read.

The analysis path decodes with libsndfile alone (see :func:`sa_core.audio.load_audio`).
That covers WAV, FLAC, MP3 and OGG/Vorbis/Opus, but **not** AAC in MP4/M4A or WebM --
the containers a phone recording or a YouTube stream actually arrives in. An imported
file in one of those formats cannot be analysed until it is transcoded.

The transcoder is a separate, optional step performed once at import time so the hot
analysis path stays libsndfile-only and dependency-free. Select the backend with
``audio.transcoder``; ``ffmpeg`` is imported lazily and raises an actionable error only
when it is actually selected, matching the VAD/diarization/search backend convention.
"""

from __future__ import annotations

import shutil
import subprocess
from abc import ABC, abstractmethod
from pathlib import Path

import soundfile as sf

from sa_core.exceptions import InvalidAudioError, ModelUnavailableError

#: The container imports are normalised to. FLAC is lossless, keeps every channel and
#: is one of the formats the analysis path already reads without a dependency.
NORMALIZED_SUFFIX = ".flac"

#: A file whose header libsndfile can read is imported as-is, with no transcode.
READABLE_SUFFIXES = frozenset(sf.available_formats())


class AudioTranscoder(ABC):
    """Converts an audio file the analysis path cannot read into one it can."""

    @abstractmethod
    def is_readable(self, path: Path) -> bool:
        """Whether :func:`sa_core.audio.load_audio` can decode ``path`` directly."""

    @abstractmethod
    def transcode(self, source: Path, destination: Path) -> Path:
        """Write ``source`` to ``destination`` and return the written path."""

    def to_supported(self, source: Path, destination_dir: Path) -> tuple[Path, bool]:
        """Return ``(path, transcoded)`` for ``source`` staged into ``destination_dir``.

        A readable file keeps its own name and suffix; anything else is transcoded to
        :data:`NORMALIZED_SUFFIX` next to it. The caller owns the returned path.
        """
        if self.is_readable(source):
            return source, False
        destination = destination_dir / (source.stem + NORMALIZED_SUFFIX)
        return self.transcode(source, destination), True


class SndfileOnlyTranscoder(AudioTranscoder):
    """Declines every file libsndfile cannot read, and transcodes none of them.

    The default, so a deployment without ffmpeg keeps working exactly as before: an
    unreadable import is rejected with an actionable message instead of silently
    pulling in a binary that may not be installed.
    """

    def is_readable(self, path: Path) -> bool:
        try:
            sf.info(path)
        except Exception:
            return False
        return True

    def transcode(self, source: Path, destination: Path) -> Path:
        raise ModelUnavailableError(
            f"'{source.suffix or source.name}' needs transcoding, which this "
            "installation cannot do: the container is not one libsndfile reads "
            "(AAC/M4A, WebM). Set audio.transcoder to 'ffmpeg' and install ffmpeg."
        )


class FfmpegTranscoder(AudioTranscoder):
    """Transcodes through the ``ffmpeg`` binary, imported lazily at first use."""

    def __init__(self, *, timeout_seconds: float = 120.0, log_level: str = "error") -> None:
        self.timeout_seconds = timeout_seconds
        self.log_level = log_level

    def _binary(self) -> str:
        binary = shutil.which("ffmpeg")
        if binary is None:
            raise ModelUnavailableError(
                "audio.transcoder is 'ffmpeg' but the ffmpeg binary was not found on "
                "PATH. Install ffmpeg, or set audio.transcoder to 'sndfile' to accept "
                "only the containers libsndfile already reads."
            )
        return binary

    def is_readable(self, path: Path) -> bool:
        # ffmpeg reads everything libsndfile does, so probe it first and skip the
        # transcode entirely when the cheap check already succeeds.
        try:
            sf.info(path)
        except Exception:
            return False
        return True

    def transcode(self, source: Path, destination: Path) -> Path:
        binary = self._binary()
        command = [
            binary,
            "-nostdin",
            "-hide_banner",
            "-loglevel",
            self.log_level,
            "-y",
            "-i",
            str(source),
            "-vn",
            "-map_metadata",
            "-1",
            str(destination),
        ]
        try:
            completed = subprocess.run(  # noqa: S603 - fixed argv, no shell
                command,
                capture_output=True,
                text=True,
                timeout=self.timeout_seconds,
                check=False,
            )
        except subprocess.CalledProcessError as exc:
            # check=False means a non-zero exit is returned rather than raised; this
            # only fires if the run itself errored, and is reported the same way.
            detail = (exc.stderr or "").strip().splitlines()
            reason = detail[-1] if detail else f"exit code {exc.returncode}"
            raise InvalidAudioError(f"Unable to transcode '{source.name}': {reason}") from exc
        except subprocess.TimeoutExpired as exc:
            raise InvalidAudioError(
                f"Transcoding '{source.name}' timed out after {self.timeout_seconds:.0f}s"
            ) from exc
        except OSError as exc:
            raise ModelUnavailableError(
                f"ffmpeg could not be started ({exc}). Install ffmpeg, or set "
                "audio.transcoder to 'sndfile'."
            ) from exc
        if completed.returncode != 0 or not destination.is_file():
            detail = (completed.stderr or "").strip().splitlines()
            reason = detail[-1] if detail else f"exit code {completed.returncode}"
            raise InvalidAudioError(f"Unable to transcode '{source.name}': {reason}")
        if destination.stat().st_size == 0:
            destination.unlink(missing_ok=True)
            raise InvalidAudioError(f"Transcoding '{source.name}' produced an empty file")
        return destination


def create_transcoder(name: str) -> AudioTranscoder:
    """Build the transcoder named by ``audio.transcoder``.

    The heavy path is imported inside the branch so selecting ``sndfile`` never pulls
    in the ffmpeg implementation.
    """
    if name == "sndfile":
        return SndfileOnlyTranscoder()
    if name == "ffmpeg":
        return FfmpegTranscoder()
    raise ValueError("audio.transcoder must be one of: sndfile, ffmpeg")
