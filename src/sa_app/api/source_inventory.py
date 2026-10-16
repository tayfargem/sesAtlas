"""Shared data-source inventory for JSON and server-rendered UIs."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from sa_app.config import ApplicationConfig
from sa_app.data_sources import DataSourceRegistry, inspect_source, library_store_stats


def directory_entries(target: Path) -> list[dict[str, str]]:
    """List every entry in ``target`` for the source browser.

    Nothing is filtered: dotfiles, symlinks and files of any extension are all
    included so operators can see the whole directory. Directories sort before
    files, both case-insensitively, for a stable order. The caller keeps
    ``target`` inside the allowed roots; this helper only reads the directory.
    """
    children = sorted(target.iterdir(), key=lambda item: (not item.is_dir(), item.name.lower()))
    return [
        {
            "name": child.name,
            "path": str(child),
            "kind": "directory" if child.is_dir() else "file",
        }
        for child in children
    ]


def available_data_sources(
    registry: DataSourceRegistry, config: ApplicationConfig
) -> list[dict[str, Any]]:
    """Return sources visible to the configured data roots, including built-ins."""
    allowed_roots = [path.expanduser().resolve() for path in config.api.allowed_data_roots]
    sources = [
        item
        for item in registry.list()
        if any(
            Path(item["path"]).expanduser().resolve() == root
            or Path(item["path"]).expanduser().resolve().is_relative_to(root)
            for root in allowed_roots
        )
    ]
    database = config.paths.database
    database_path = database.expanduser()
    already_registered = any(
        Path(item["path"]).expanduser().resolve() == database_path.resolve() for item in sources
    )
    if database_path.is_file() and not already_registered:
        active = inspect_source(database_path, "database")
        sources.insert(
            0,
            {
                "id": "active-database",
                "name": "Aktif konuşmacı veritabanı",
                "enabled": True,
                "managed": False,
                **active,
            },
        )
    stats = library_store_stats(config.paths.enrollment)
    sources.append(
        {
            "id": "library-store",
            "name": "Kütüphane (eski saklanan kayıtlar)",
            # No enrolment path writes to the store anymore: references play
            # from their original source files. It stays selectable only while
            # it still holds audio retained by an older version.
            "enabled": stats["fileCount"] > 0,
            "managed": False,
            "sourceType": "library",
            "path": str(config.paths.enrollment.resolve()),
            "stats": stats,
        }
    )
    return sources
