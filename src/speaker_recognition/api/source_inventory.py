"""Shared data-source inventory for JSON and server-rendered UIs."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from speaker_recognition.config import ApplicationConfig
from speaker_recognition.data_sources import DataSourceRegistry, inspect_source, library_store_stats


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
        Path(item["path"]).expanduser().resolve() == database_path.resolve()
        for item in sources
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
    sources.append(
        {
            "id": "library-store",
            "name": "Kütüphane (saklanan referans kayıtları)",
            "enabled": config.enrollment.store_reference_audio,
            "managed": False,
            "sourceType": "library",
            "path": str(config.paths.enrollment.resolve()),
            "stats": library_store_stats(config.paths.enrollment),
        }
    )
    return sources
