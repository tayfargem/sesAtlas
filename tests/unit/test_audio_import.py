"""Unit tests for importing audio from outside the registered data sources.

Covers the SSRF screen, filename sanitising, staging into the imports data source,
the transcoder fallback for containers libsndfile cannot read, the retention sweep and
the boundary schemas. Nothing here reaches the network or writes outside a tmp_path.
"""

from __future__ import annotations

import socket
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from sa_app.audio_import import (
    ImportRejectedError,
    enforce_audio_limits,
    ensure_imports_source,
    import_item_name,
    reject_private_url,
    safe_stem,
    stage_upload,
    sweep_imports,
)
from sa_app.config.assembly import ApplicationConfig
from sa_app.data_sources import DataSourceRegistry
from sa_core.audio import SndfileOnlyTranscoder, create_transcoder
from sa_core.exceptions import InvalidAudioError, ModelUnavailableError


def _registry(tmp_path: Path) -> tuple[DataSourceRegistry, Path]:
    registry = DataSourceRegistry(tmp_path / "sources.db")
    return registry, tmp_path / "imports"


def _wav_bytes(seconds: float = 0.5, sample_rate: int = 16000) -> bytes:
    import io

    buffer = io.BytesIO()
    sf.write(
        buffer,
        np.zeros(int(seconds * sample_rate), dtype="float32"),
        sample_rate,
        format="WAV",
    )
    return buffer.getvalue()


def _m4a_lookalike() -> bytes:
    """Bytes with an .m4a name that libsndfile cannot decode."""
    return b"\x00\x00\x00\x20ftypM4A not a real aac stream"


# --- the SSRF screen ---------------------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/a.mp3",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.5/internal.wav",
        "http://192.168.1.1/a.wav",
        "http://[::1]/a.wav",
        "http://0.0.0.0/a.wav",
        "http://localhost/a.wav",
        "http://box.local/a.wav",
        "file:///etc/passwd",
        "ftp://example.com/a.wav",
        "gopher://example.com/",
    ],
)
def test_non_public_and_non_http_urls_are_refused(url: str) -> None:
    with pytest.raises(ImportRejectedError):
        reject_private_url(url)


def test_a_literal_public_address_passes_without_dns() -> None:
    def _must_not_resolve(*args, **kwargs):  # pragma: no cover - must never run
        raise AssertionError("a literal address must not trigger a DNS lookup")

    assert reject_private_url("https://93.184.216.34/a.mp3", resolver=_must_not_resolve)


def test_a_host_resolving_to_a_private_address_is_refused() -> None:
    """DNS rebinding defence: the resolved address is checked, not just the hostname."""

    def _resolver(host: str, port: int, *args, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.1.2.3", port))]

    with pytest.raises(ImportRejectedError, match="non-public"):
        reject_private_url("https://sneaky.example.com/a.mp3", resolver=_resolver)


def test_a_host_resolving_to_a_public_address_passes() -> None:
    def _resolver(host: str, port: int, *args, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", port))]

    assert reject_private_url("https://ok.example.com/a.mp3", resolver=_resolver)


def test_an_unresolvable_host_is_refused_not_crashed() -> None:
    def _resolver(*args, **kwargs):
        raise socket.gaierror("no such host")

    with pytest.raises(ImportRejectedError, match="resolve"):
        reject_private_url("https://nope.invalid/a.mp3", resolver=_resolver)


# --- filename handling -------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("../../etc/passwd", "passwd"),
        ("a b*c?.wav", "a_b_c"),
        ("...", "import"),
        ("日本語", "import"),
        ("", "import"),
    ],
)
def test_stems_cannot_escape_or_disappear(raw: str, expected: str) -> None:
    assert safe_stem(raw) == expected


def test_a_stem_never_contains_a_separator() -> None:
    for raw in ("a/b/c.wav", "..\\..\\win.wav", "/etc/shadow"):
        assert "/" not in safe_stem(raw)
        assert "\\" not in safe_stem(raw)


def test_a_very_long_name_is_capped() -> None:
    assert len(safe_stem("x" * 500)) <= 80


# --- speaker subfolder handling ----------------------------------------------
#
# An import made to enrol is staged under a speaker subfolder so enrolment, which
# reads speaker folders rather than root files, can use it. The id becomes both a
# directory name and the enrolled speaker's external id, so it is validated as a
# single safe path segment — but, unlike a filename, Unicode is preserved.


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("ayse", "ayse"),
        ("  Ali Kaya  ", "Ali Kaya"),
        ("Example Speaker", "Example Speaker"),
    ],
)
def test_a_speaker_id_is_preserved(raw: str, expected: str) -> None:
    assert import_item_name(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "   ",
        ".",
        "..",
        ".hidden",
        "trailing.",
        "a/b",
        "..\\escape",
        "c:name",
        "a*b",
        "a?b",
        'quote"name',
        "pipe|name",
        "x\x00y",
    ],
)
def test_a_dangerous_speaker_id_is_refused(raw: str) -> None:
    with pytest.raises(ImportRejectedError):
        import_item_name(raw)


def test_a_speaker_id_is_length_capped() -> None:
    assert len(import_item_name("x" * 500)) <= 80


# --- staging -----------------------------------------------------------------


def test_an_upload_is_selectable_through_the_ordinary_pipeline(tmp_path: Path) -> None:
    """The whole point of staging as a data source: the normal resolver accepts it."""
    registry, root = _registry(tmp_path)
    imported = stage_upload(
        registry, root, _wav_bytes(), filename="kayit.wav", transcoder=create_transcoder("sndfile")
    )

    assert imported.source_id
    assert imported.transcoded is False
    # Addressable exactly the way /ui/analyze addresses a registered source file.
    resolved = registry.resolve_audio(imported.source_id, imported.relative_path)
    assert resolved == Path(imported.path)
    assert resolved.is_file()


def test_the_imports_source_is_registered_once_and_kept_enabled(tmp_path: Path) -> None:
    """The row is keyed on its path, so a second import reuses it rather than failing."""
    registry, root = _registry(tmp_path)
    first = ensure_imports_source(registry, root)
    assert ensure_imports_source(registry, root) == first
    assert len(registry.list()) == 1

    registry.update(first, enabled=False)
    assert ensure_imports_source(registry, root) == first
    assert registry.get(first)["enabled"] is True


def test_an_empty_upload_is_refused(tmp_path: Path) -> None:
    registry, root = _registry(tmp_path)
    with pytest.raises(ImportRejectedError, match="empty"):
        stage_upload(registry, root, b"", filename="a.wav", transcoder=create_transcoder("sndfile"))


def test_repeated_uploads_do_not_overwrite_each_other(tmp_path: Path) -> None:
    registry, root = _registry(tmp_path)
    transcoder = create_transcoder("sndfile")
    first = stage_upload(registry, root, _wav_bytes(), filename="kayit.wav", transcoder=transcoder)
    second = stage_upload(registry, root, _wav_bytes(), filename="kayit.wav", transcoder=transcoder)

    assert first.relative_path != second.relative_path
    assert first.path.is_file() and second.path.is_file()


def test_a_named_import_lands_in_that_speaker_subfolder(tmp_path: Path) -> None:
    """Naming a speaker stages the file where enrolment reads speaker folders."""
    from sa_speaker.enrollment.batch import entries_from_directory

    registry, root = _registry(tmp_path)
    imported = stage_upload(
        registry,
        root,
        _wav_bytes(),
        filename="kayit.wav",
        transcoder=create_transcoder("sndfile"),
        item="ayse",
    )

    assert imported.relative_path == "ayse/kayit.wav"
    assert imported.path == root / "ayse" / "kayit.wav"
    assert imported.path.is_file()
    # The staged folder is exactly what batch enrolment scans.
    assert [entry.speaker_id for entry in entries_from_directory(root)] == ["ayse"]


def test_named_imports_for_one_speaker_accumulate(tmp_path: Path) -> None:
    """A second recording for the same speaker joins the folder instead of replacing."""
    registry, root = _registry(tmp_path)
    transcoder = create_transcoder("sndfile")
    first = stage_upload(
        registry, root, _wav_bytes(), filename="one.wav", transcoder=transcoder, item="ayse"
    )
    second = stage_upload(
        registry, root, _wav_bytes(), filename="two.wav", transcoder=transcoder, item="ayse"
    )

    assert first.relative_path == "ayse/one.wav"
    assert second.relative_path == "ayse/two.wav"
    assert sorted(path.name for path in (root / "ayse").iterdir()) == ["one.wav", "two.wav"]


def test_an_undecodable_upload_names_the_transcoder_setting(tmp_path: Path) -> None:
    """A .m4a the analysis path cannot read must say what to change, not just fail."""
    registry, root = _registry(tmp_path)
    with pytest.raises(ModelUnavailableError, match="audio.transcoder"):
        stage_upload(
            registry,
            root,
            _m4a_lookalike(),
            filename="phone.m4a",
            transcoder=create_transcoder("sndfile"),
        )


def test_a_failed_import_leaves_nothing_behind(tmp_path: Path) -> None:
    registry, root = _registry(tmp_path)
    with pytest.raises(ModelUnavailableError):
        stage_upload(
            registry,
            root,
            _m4a_lookalike(),
            filename="phone.m4a",
            transcoder=create_transcoder("sndfile"),
        )
    assert not any(root.glob("phone*"))


# --- transcoder selection ----------------------------------------------------


def test_the_sndfile_transcoder_never_pulls_in_ffmpeg() -> None:
    assert isinstance(create_transcoder("sndfile"), SndfileOnlyTranscoder)


def test_an_unknown_transcoder_is_a_value_error() -> None:
    with pytest.raises(ValueError, match="sndfile, ffmpeg"):
        create_transcoder("magic")


def test_a_readable_file_passes_through_untouched(tmp_path: Path) -> None:
    wav = tmp_path / "a.wav"
    wav.write_bytes(_wav_bytes())
    result, was_transcoded = create_transcoder("sndfile").to_supported(wav, tmp_path)
    assert result == wav
    assert was_transcoded is False


# --- duration limits ---------------------------------------------------------


def test_an_over_long_import_is_refused_with_its_length(tmp_path: Path) -> None:
    config = ApplicationConfig().model_copy(
        update={"audio": ApplicationConfig().audio.model_copy(update={"max_duration_seconds": 1.0})}
    )
    path = tmp_path / "long.wav"
    path.write_bytes(_wav_bytes(seconds=3.0))

    with pytest.raises(InvalidAudioError, match="over the"):
        enforce_audio_limits(path, config.audio)


def test_a_file_within_the_limit_passes(tmp_path: Path) -> None:
    config = ApplicationConfig()
    path = tmp_path / "short.wav"
    path.write_bytes(_wav_bytes(seconds=0.5))
    assert enforce_audio_limits(path, config.audio) == path


# --- retention ---------------------------------------------------------------


def test_the_sweep_removes_only_files_older_than_the_retention(tmp_path: Path) -> None:
    old = tmp_path / "old.flac"
    new = tmp_path / "new.flac"
    old.write_bytes(b"x")
    new.write_bytes(b"x")
    import os

    os.utime(old, (0, 0))  # epoch: unambiguously past any retention

    assert sweep_imports(tmp_path, retention_hours=1.0) == 1
    assert not old.exists()
    assert new.exists()


def test_zero_retention_disables_the_sweep(tmp_path: Path) -> None:
    keep = tmp_path / "keep.flac"
    keep.write_bytes(b"x")
    assert sweep_imports(tmp_path, retention_hours=0.0) == 0
    assert keep.exists()


def test_the_sweep_keeps_a_speaker_folder_with_recent_audio(tmp_path: Path) -> None:
    """A named import is a folder; the sweep must not delete fresh ones on startup."""
    import os

    folder = tmp_path / "ayse"
    folder.mkdir()
    recent = folder / "recent.flac"
    stale = folder / "stale.flac"
    recent.write_bytes(b"x")
    stale.write_bytes(b"x")
    os.utime(stale, (0, 0))

    assert sweep_imports(tmp_path, retention_hours=1.0) == 1
    assert recent.exists()
    assert not stale.exists()
    assert folder.is_dir(), "the folder stays while it still holds current audio"


def test_the_sweep_removes_a_fully_stale_speaker_folder(tmp_path: Path) -> None:
    import os

    folder = tmp_path / "ayse"
    folder.mkdir()
    stale = folder / "stale.flac"
    stale.write_bytes(b"x")
    os.utime(stale, (0, 0))

    assert sweep_imports(tmp_path, retention_hours=1.0) == 1
    assert not folder.exists()


def test_sweeping_a_missing_directory_is_not_an_error(tmp_path: Path) -> None:
    assert sweep_imports(tmp_path / "absent", retention_hours=1.0) == 0
