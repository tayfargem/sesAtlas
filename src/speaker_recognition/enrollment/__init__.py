"""Compatibility shim: this module now lives in :mod:`sa_speaker.enrollment`."""

from sa_speaker.enrollment import (
    BatchEnrollmentEntry,
    EnrollmentService,
    analyze_gsm_folder,
    analyze_named_gsm_folder,
    enroll_batch,
    ensure_profile_sub_centers,
    entries_from_directory,
    entries_from_external_mapping,
    entries_from_gsm_directory,
    entries_from_manifest,
    filter_entries_by_phones,
    gsm_inventory,
    register_gsm_recordings_split,
    serialize_gsm_report,
    write_gsm_csv_report,
)

__all__ = [
    "BatchEnrollmentEntry",
    "EnrollmentService",
    "analyze_gsm_folder",
    "analyze_named_gsm_folder",
    "enroll_batch",
    "ensure_profile_sub_centers",
    "entries_from_directory",
    "entries_from_external_mapping",
    "entries_from_gsm_directory",
    "entries_from_manifest",
    "filter_entries_by_phones",
    "gsm_inventory",
    "register_gsm_recordings_split",
    "serialize_gsm_report",
    "write_gsm_csv_report",
]
