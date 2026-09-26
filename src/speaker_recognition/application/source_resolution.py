"""Compatibility shim: this module now lives in :mod:`sa_app.application.source_resolution`."""

from sa_app.application.source_resolution import (
    FolderSourceRegistry,
    PlaybackSource,
    SourceExpiredError,
    SourcePathError,
    SourceResolutionError,
    resolve_process_source,
)

__all__ = [
    "FolderSourceRegistry",
    "PlaybackSource",
    "SourceExpiredError",
    "SourcePathError",
    "SourceResolutionError",
    "resolve_process_source",
]
