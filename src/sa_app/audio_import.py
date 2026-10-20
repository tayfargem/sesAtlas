"""Importing audio from outside the registered data sources.

Two entry points bring a file in from the operator's side of the world:

* a **browser upload** of a file already on the machine, and
* a **fetched URL** (a YouTube link, or any direct audio URL).

Both stage the result as a *real file* under ``paths.imports``, which is registered as
a folder data source. That is the whole point of the design: the inference executor
only ever receives a filesystem path (``InferenceRequest.path``), and
``DataSourceRegistry.resolve_audio`` only accepts a relative path inside a registered
folder source. Staging the import as an ordinary managed source therefore makes it
analysable, enrollable and re-runnable with no new job type and no retention token.

A file the analysis path cannot decode (AAC/M4A, WebM -- what a phone recording or a
YouTube stream actually arrives as) is normalised once here through the configured
:class:`~sa_core.audio.AudioTranscoder`, so the hot analysis path stays libsndfile-only.
"""

from __future__ import annotations

import contextlib
import hashlib
import ipaddress
import logging
import re
import shutil
import socket
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from sa_app.audio_duration import DurationProbe
from sa_app.data_sources import AUDIO_SUFFIXES, DataSourceRegistry
from sa_core.audio import AudioTranscoder
from sa_core.config.models import AudioConfig
from sa_core.exceptions import InvalidAudioError

logger = logging.getLogger("sa_app.audio_import")

IMPORTS_SOURCE_ID = "imports"
IMPORTS_SOURCE_NAME = "İçe aktarılan dosyalar"

#: Only these schemes are fetched; anything else (``file://``, ``ftp://``, ``data:``)
#: would turn the endpoint into a local-file reader or an arbitrary protocol handler.
ALLOWED_URL_SCHEMES = frozenset({"http", "https"})

#: Characters kept in a staged filename. The stem is operator-supplied (a URL path or
#: an uploaded filename), so it is reduced to a conservative set and length-capped
#: rather than trusted as a path.
_UNSAFE_STEM = re.compile(r"[^A-Za-z0-9._-]+")

#: A fetched name that sanitises to nothing (all punctuation, non-Latin script) still
#: needs a stable stem, so fall back to this rather than writing ".flac".
_FALLBACK_STEM = "import"

#: Characters an operator-supplied speaker id may not contain. The id becomes a
#: directory name and, for enrolment, the speaker's ``external_id``, so it must stay a
#: single path segment: separators enable traversal and the rest are illegal on Windows.
_ITEM_FORBIDDEN = re.compile(r'[/\\\x00-\x1f<>:"|?*]')


class ImportRejectedError(ValueError):
    """The import was refused before any bytes were written."""


@dataclass(frozen=True, slots=True)
class ImportedFile:
    """A staged import, addressable through the ordinary data-source pipeline."""

    path: Path
    relative_path: str
    source_id: str
    original_name: str
    transcoded: bool
    byte_size: int


def safe_stem(name: str, *, max_length: int = 80) -> str:
    """Reduce an operator-supplied name to a safe single path segment.

    Uploaded filenames and URL paths both arrive here, so separators, traversal
    segments and control characters must not survive.
    """
    base = Path(str(name).replace("\\", "/")).name
    stem = _UNSAFE_STEM.sub("_", Path(base).stem).strip("._")
    stem = stem[:max_length].strip("._")
    return stem or _FALLBACK_STEM


def import_item_name(name: str, *, max_length: int = 80) -> str:
    """Validate an operator-supplied speaker id used as the import subfolder.

    The value becomes a directory name under the imports root and, when the import
    is enrolled, the speaker's ``external_id``. It must therefore be a single safe
    path segment. Unicode is preserved so a name typed as ``Ayşe`` stays as typed,
    unlike :func:`safe_stem`, which reduces an untrusted *filename* to ASCII.
    """
    item = str(name).strip()
    if _ITEM_FORBIDDEN.search(item):
        raise ImportRejectedError(
            f"Invalid speaker id {name!r}: use a plain name without path separators."
        )
    if item in {"", ".", ".."} or item.startswith(".") or item.endswith("."):
        raise ImportRejectedError(
            "A speaker id is required to import under a speaker, and it may not be "
            f"a hidden or relative name: {name!r}"
        )
    item = item[:max_length].strip()
    if not item:
        raise ImportRejectedError("A speaker id is required to import under a speaker.")
    return item


def ensure_imports_source(
    registry: DataSourceRegistry, root: Path, *, name: str = IMPORTS_SOURCE_NAME
) -> str:
    """Register ``root`` as the managed imports source and return its id.

    Idempotent and keyed on the *path*, not on a fixed id: ``add`` mints its own id, so
    looking the row up by the folder it points at is what makes a second import reuse
    the first source instead of failing on the unique-path constraint. A row that
    exists but was disabled is re-enabled, because the import endpoints have no other
    way to reach it.
    """
    root = root.expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    for source in registry.list():
        if source.get("sourceType") != "folder":
            continue
        if Path(str(source.get("path"))).expanduser().resolve() != root:
            continue
        source_id = str(source["id"])
        if not source.get("enabled", True):
            registry.update(source_id, enabled=True)
        return source_id
    created = registry.add(name=name, path=root, source_type="folder", folder_layout="flat")
    return str(created["id"])


def stage_upload(
    registry: DataSourceRegistry,
    root: Path,
    payload: bytes,
    *,
    filename: str | None,
    transcoder: AudioTranscoder,
    item: str | None = None,
) -> ImportedFile:
    """Stage an uploaded file under ``root`` and return its addressable form.

    ``item`` names the speaker subfolder the file is staged under. It is required to
    import a file the enrol screen can use (enrolment reads speaker subfolders), and
    is ``None`` for a plain analyse import that lands flat at the root. The payload is
    written to a temporary file first so the transcoder never sees a name that has not
    been sanitised, and so a rejected upload leaves nothing behind.
    """
    if not payload:
        raise ImportRejectedError("The uploaded file is empty.")
    source_id = ensure_imports_source(registry, root)
    target_root = Path(root).expanduser().resolve()
    suffix = Path(filename or "").suffix.lower()
    if suffix not in AUDIO_SUFFIXES:
        # Not fatal: a browser may hand over a container libsndfile reads under an
        # unexpected extension, and ffmpeg sniffs the real format. Record the
        # original suffix so ffmpeg can still be given a hint.
        suffix = ""

    with tempfile.TemporaryDirectory(prefix="sesatlas-import-") as staging:
        staged = Path(staging) / f"{safe_stem(filename or _FALLBACK_STEM)}{suffix or '.bin'}"
        staged.write_bytes(payload)
        final = _commit(
            registry,
            target_root,
            staged,
            transcoder,
            filename or staged.name,
            source_id,
            item=item,
        )
    return final


def _commit(
    registry: DataSourceRegistry,
    target_root: Path,
    staged: Path,
    transcoder: AudioTranscoder,
    original_name: str,
    source_id: str,
    *,
    item: str | None = None,
) -> ImportedFile:
    """Transcode if needed, move into place under a collision-free name, and address it."""
    stem = safe_stem(original_name)
    readable, was_transcoded = transcoder.to_supported(staged, staged.parent)
    destination = _unique_path(target_root, readable.name, stem, item)
    if readable != destination:
        destination.parent.mkdir(parents=True, exist_ok=True)
        try:
            readable.replace(destination)
        except OSError:
            # The staging directory can sit on another filesystem (a tmpfs /tmp
            # against the data volume), where rename is EXDEV. Copy and unlink.
            shutil.copy2(readable, destination)
            readable.unlink(missing_ok=True)
    relative = destination.relative_to(target_root).as_posix()
    # Address it exactly the way the analyse pipeline does, so an import is
    # provably selectable before the caller is told it succeeded.
    registry.resolve_audio(source_id, relative)
    return ImportedFile(
        path=destination,
        relative_path=relative,
        source_id=source_id,
        original_name=original_name,
        transcoded=was_transcoded,
        byte_size=destination.stat().st_size,
    )


def _unique_path(root: Path, produced_name: str, stem: str, item: str | None = None) -> Path:
    """Pick a free destination, keeping the transcoder's extension when it changed one.

    ``item`` places the file inside that speaker subfolder; the caller has already
    validated it as a single safe path segment. Without one the file lands at the root.
    """
    suffix = Path(produced_name).suffix
    directory = root / item if item else root
    candidate = directory / f"{stem}{suffix}"
    counter = 2
    while candidate.exists():
        candidate = directory / f"{stem}-{counter}{suffix}"
        counter += 1
    return candidate


#: ``socket.getaddrinfo``'s shape, narrowed so a test can inject a resolver and mypy
#: does not read the function object as a type.
Resolver = Callable[..., list[tuple[Any, ...]]]


def reject_private_url(url: str, *, resolver: Resolver = socket.getaddrinfo) -> str:
    """Validate a URL for fetching and return it normalised.

    A user-supplied URL is a server-side request forgery vector: without this check the
    endpoint would happily fetch ``http://169.254.169.254/`` (cloud metadata) or an
    internal service on the operator's network. The host is resolved and every address
    it maps to must be publicly routable.
    """
    parsed = urlparse(str(url).strip())
    if parsed.scheme.lower() not in ALLOWED_URL_SCHEMES:
        raise ImportRejectedError(
            f"Only http and https URLs can be imported (got '{parsed.scheme or 'none'}')."
        )
    host = parsed.hostname
    if not host:
        raise ImportRejectedError("The URL has no host.")
    if host.lower() in {"localhost", "localhost.localdomain"} or host.lower().endswith(".local"):
        raise ImportRejectedError("Local and link-local addresses cannot be imported.")
    try:
        # A literal address skips DNS; still run it through the same address check.
        addresses = [ipaddress.ip_address(host)]
    except ValueError:
        try:
            resolved = resolver(host, parsed.port or (443 if parsed.scheme == "https" else 80))
        except OSError as exc:
            raise ImportRejectedError(f"Could not resolve '{host}': {exc}") from exc
        if not resolved:
            raise ImportRejectedError(f"Could not resolve '{host}'.") from None
        addresses = []
        for entry in resolved:
            sockaddr = entry[4]
            if not sockaddr:
                continue
            try:
                addresses.append(ipaddress.ip_address(sockaddr[0]))
            except ValueError:
                continue
    if not addresses:
        raise ImportRejectedError(f"Could not resolve '{host}'.")
    for address in addresses:
        if not address.is_global or address.is_multicast:
            raise ImportRejectedError(
                f"'{host}' resolves to the non-public address {address}, which cannot be imported."
            )
    return str(url).strip()


def fetch_url(
    registry: DataSourceRegistry,
    root: Path,
    url: str,
    *,
    transcoder: AudioTranscoder,
    audio: AudioConfig,
    max_bytes: int,
    timeout_seconds: float,
    max_duration_seconds: float,
    item: str | None = None,
) -> ImportedFile:
    """Fetch one audio stream from ``url`` into the imports source.

    ``item`` names the speaker subfolder the download is staged under, mirroring
    :func:`stage_upload`; it is ``None`` for a plain analyse import.

    The downloader is imported inside this function so that a deployment which never
    imports a URL does not need the dependency installed, and a missing one raises an
    actionable error rather than an ImportError at module import time.
    """
    from sa_core.media.download import AudioDownloaderUnavailableError, download_audio_url

    validated = reject_private_url(url)
    source_id = ensure_imports_source(registry, root)
    target_root = Path(root).expanduser().resolve()
    with tempfile.TemporaryDirectory(prefix="sesatlas-fetch-") as staging:
        try:
            downloaded = download_audio_url(
                validated,
                Path(staging),
                max_bytes=max_bytes,
                timeout_seconds=timeout_seconds,
                max_duration_seconds=max_duration_seconds,
            )
        except AudioDownloaderUnavailableError as exc:
            raise ImportRejectedError(str(exc)) from exc
        final = _commit(
            registry,
            target_root,
            downloaded.path,
            transcoder,
            downloaded.suggested_name,
            source_id,
            item=item,
        )
    if final.byte_size > max_bytes:
        final.path.unlink(missing_ok=True)
        raise ImportRejectedError(f"The download exceeded {max_bytes} bytes.")
    return final


def enforce_audio_limits(path: Path, audio: AudioConfig) -> Path:
    """Reject an import that the analysis path could never use.

    ``audio.max_duration_seconds`` with ``over_duration_policy='reject'`` is enforced
    in the preprocessor, but only when a file is actually analysed. Checking here turns
    a silent over-length truncation into an immediate, named error.
    """
    seconds = DurationProbe().duration(path)
    if seconds is not None and seconds > audio.max_duration_seconds:
        raise InvalidAudioError(
            f"The imported audio is {seconds:.0f}s, over the "
            f"{audio.max_duration_seconds:.0f}s analysis limit."
        )
    return path


def fingerprint(payload: bytes) -> str:
    """Stable content hash, used to name a repeat upload of the same file."""
    return hashlib.sha256(payload).hexdigest()[:16]


def sweep_imports(root: Path, *, retention_hours: float, now: float | None = None) -> int:
    """Delete staged imports older than ``retention_hours``; return how many went.

    Zero retention disables the sweep entirely, which is what an operator who wants to
    keep every import chooses. A speaker folder is treated as one item: its stale
    files go, and the folder itself only goes once nothing current is left inside.
    """
    if retention_hours <= 0:
        return 0
    cutoff = (time.time() if now is None else now) - retention_hours * 3600.0
    removed = 0
    root = Path(root).expanduser()
    if not root.is_dir():
        return 0
    for entry in root.iterdir():
        try:
            if entry.is_dir():
                removed += _sweep_directory(entry, cutoff)
            elif entry.stat().st_mtime < cutoff:
                entry.unlink()
                removed += 1
        except OSError as exc:
            logger.warning("import_sweep_failed path=%s error=%s", entry, exc)
    return removed


def _sweep_directory(directory: Path, cutoff: float) -> int:
    """Delete stale files under a speaker folder, then drop the folder if it emptied.

    A folder holds one file per recording, so it survives while any of them is newer
    than the cutoff and is only removed once every file inside is stale.
    """
    removed = 0
    for entry in directory.iterdir():
        try:
            if entry.is_dir():
                removed += _sweep_directory(entry, cutoff)
            elif entry.stat().st_mtime < cutoff:
                entry.unlink()
                removed += 1
        except OSError as exc:
            logger.warning("import_sweep_failed path=%s error=%s", entry, exc)
    with contextlib.suppress(OSError):
        directory.rmdir()
    return removed
