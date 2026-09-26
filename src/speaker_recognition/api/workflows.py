"""Compatibility shim: this module now lives in :mod:`sa_app.api.workflows`."""

from sa_app.api.workflows import (
    ApplicationConfig,
    ApplicationServices,
    DataSourceRegistry,
    analyze_data_source_file,
    enroll_batch,
    enroll_data_source,
    entries_from_directory,
    entries_from_gsm_directory,
    filter_entries_by_phones,
    folder_inventory,
    gsm_inventory,
    register_gsm_recordings_split,
    safe_ui_result,
    source_audio_choices,
)

__all__ = [
    "ApplicationConfig",
    "ApplicationServices",
    "DataSourceRegistry",
    "analyze_data_source_file",
    "enroll_batch",
    "enroll_data_source",
    "entries_from_directory",
    "entries_from_gsm_directory",
    "filter_entries_by_phones",
    "folder_inventory",
    "gsm_inventory",
    "register_gsm_recordings_split",
    "safe_ui_result",
    "source_audio_choices",
]
