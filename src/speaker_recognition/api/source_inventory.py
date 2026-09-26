"""Compatibility shim: this module now lives in :mod:`sa_app.api.source_inventory`."""

from sa_app.api.source_inventory import (
    ApplicationConfig,
    DataSourceRegistry,
    available_data_sources,
    inspect_source,
    library_store_stats,
)

__all__ = [
    "ApplicationConfig",
    "DataSourceRegistry",
    "available_data_sources",
    "inspect_source",
    "library_store_stats",
]
