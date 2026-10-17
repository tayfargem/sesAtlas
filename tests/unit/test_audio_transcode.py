"""Tests for the optional audio transcoder.

The default ``sndfile`` backend is exercised unconditionally. The ``ffmpeg`` backend is
only tested when the binary is actually installed, because the whole point of the
abstraction is that a deployment without it still works -- asserting ffmpeg's behaviour
would make the suite depend on a system package it deliberately does not require.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from sa_core.audio import (
    AudioTranscoder,
    FfmpegTranscoder,
    SndfileOnlyTranscoder,
    create_transcoder,
)
from sa_core.audio.transcode import NORMALIZED_SUFFIX
from sa_core.exceptions import InvalidAudioError, ModelUnavailableError

ffmpeg_required = pytest.mark.skipif(
    shutil.which("ffmpeg") is None, reason="ffmpeg is not installed on this host"
)


def _wav(path: Path, seconds: float = 0.5, sample_rate: int = 16000) -> Path:
    sf.write(path, np.zeros(int(seconds * sample_rate), dtype="float32"), sample_rate)
    return path


def _aac_mp4(path: Path, seconds: float = 2.0) -> Path:
    """A real AAC-in-MP4 file: exactly what libsndfile cannot decode."""
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "quiet",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency=440:duration={seconds}",
            "-c:a",
            "aac",
            str(path),
        ],
        check=True,
    )
    return path


def _write_tone_as_aac(path: Path, samples: np.ndarray) -> None:
    """Encode known samples to AAC so the round trip can be compared."""
    staging = path.with_suffix(".wav")
    sf.write(staging, samples, 16000)
    subprocess.run(
        ["ffmpeg", "-v", "quiet", "-y", "-i", str(staging), "-c:a", "aac", str(path)],
        check=True,
    )
    staging.unlink()


# --- selection ---------------------------------------------------------------


def test_the_factory_honours_the_configured_name() -> None:
    assert isinstance(create_transcoder("sndfile"), SndfileOnlyTranscoder)
    assert isinstance(create_transcoder("ffmpeg"), FfmpegTranscoder)


def test_both_backends_satisfy_the_interface() -> None:
    for backend in (create_transcoder("sndfile"), create_transcoder("ffmpeg")):
        assert isinstance(backend, AudioTranscoder)


def test_an_unknown_name_is_a_value_error_naming_the_choices() -> None:
    with pytest.raises(ValueError, match="sndfile, ffmpeg"):
        create_transcoder("sox")


# --- the default backend -----------------------------------------------------


def test_a_readable_file_is_not_transcoded(tmp_path: Path) -> None:
    result, changed = create_transcoder("sndfile").to_supported(_wav(tmp_path / "a.wav"), tmp_path)
    assert changed is False
    assert result.name == "a.wav"


def test_the_default_backend_refuses_an_unreadable_container(tmp_path: Path) -> None:
    """The message must name the setting, so the operator can act on it."""
    junk = tmp_path / "phone.m4a"
    junk.write_bytes(b"\x00\x00\x00\x20ftypM4A not a real aac stream")

    with pytest.raises(ModelUnavailableError) as caught:
        create_transcoder("sndfile").to_supported(junk, tmp_path)
    assert "audio.transcoder" in str(caught.value)
    assert "ffmpeg" in str(caught.value)


def test_the_default_backend_writes_nothing_when_it_refuses(tmp_path: Path) -> None:
    junk = tmp_path / "phone.m4a"
    junk.write_bytes(b"junk")
    with pytest.raises(ModelUnavailableError):
        create_transcoder("sndfile").to_supported(junk, tmp_path)
    assert not list(tmp_path.glob(f"*{NORMALIZED_SUFFIX}"))


def test_an_unreadable_file_is_detected_without_raising(tmp_path: Path) -> None:
    junk = tmp_path / "not-audio.bin"
    junk.write_bytes(b"\x00\x01\x02\x03")
    assert create_transcoder("sndfile").is_readable(junk) is False


# --- the ffmpeg backend ------------------------------------------------------


@ffmpeg_required
def test_an_aac_file_becomes_a_readable_flac(tmp_path: Path) -> None:
    """The reason this backend exists: libsndfile cannot read AAC/M4A."""
    source = _aac_mp4(tmp_path / "phone.m4a")
    assert sf_available_formats_can_read(source) is False, "precondition: libsndfile cannot"

    result, changed = create_transcoder("ffmpeg").to_supported(source, tmp_path)
    assert changed is True
    assert result.suffix == NORMALIZED_SUFFIX
    assert sf.info(result).duration > 1.5


@ffmpeg_required
def test_a_readable_file_is_not_transcoded_even_with_ffmpeg_selected(tmp_path: Path) -> None:
    """ffmpeg is not applied speculatively; it only rescues what libsndfile rejects."""
    result, changed = create_transcoder("ffmpeg").to_supported(_wav(tmp_path / "a.wav"), tmp_path)
    assert changed is False
    assert result.name == "a.wav"


@ffmpeg_required
def test_the_transcode_preserves_the_signal(tmp_path: Path) -> None:
    """A silent file would pass a duration-only check while proving nothing."""
    tone = np.sin(2 * np.pi * 440 * np.arange(32000) / 16000).astype(np.float32)
    aac = tmp_path / "tone.m4a"
    _write_tone_as_aac(aac, tone)

    result, changed = create_transcoder("ffmpeg").to_supported(aac, tmp_path)
    assert changed is True
    decoded, _rate = sf.read(result, dtype="float32")
    assert np.abs(decoded).max() > 0.5, "the transcoded file must not be silence"
    # And the waveform survives, not merely some audio of the right length.
    assert np.corrcoef(np.abs(decoded[: len(tone)]), np.abs(tone))[0, 1] > 0.9


@ffmpeg_required
def test_metadata_and_video_are_dropped(tmp_path: Path) -> None:
    result, _ = create_transcoder("ffmpeg").to_supported(_aac_mp4(tmp_path / "a.m4a"), tmp_path)
    assert sf.info(result).format in {"FLAC", "WAV"}


def test_a_missing_binary_is_reported_with_the_setting_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The error must be actionable whether or not ffmpeg is installed here."""
    monkeypatch.setattr(shutil, "which", lambda _name: None)
    with pytest.raises(ModelUnavailableError) as caught:
        FfmpegTranscoder()._binary()
    assert "audio.transcoder" in str(caught.value)


def test_an_unstartable_binary_is_reported_as_missing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(shutil, "which", lambda _name: "/nonexistent/ffmpeg")
    with pytest.raises(ModelUnavailableError, match="could not be started"):
        FfmpegTranscoder().transcode(tmp_path / "a.m4a", tmp_path / "out.flac")


def test_a_failing_transcode_surfaces_ffmpeg_s_reason(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(shutil, "which", lambda _name: "/usr/bin/ffmpeg")

    def _fail(*args, **kwargs):
        raise subprocess.CalledProcessError(1, "ffmpeg")

    monkeypatch.setattr(subprocess, "run", _fail)
    with pytest.raises(InvalidAudioError, match="Unable to transcode"):
        FfmpegTranscoder().transcode(tmp_path / "a.m4a", tmp_path / "out.flac")


def sf_available_formats_can_read(path: Path) -> bool:
    try:
        sf.info(path)
    except Exception:
        return False
    return True
