"""Enrollment operations for the inference executor."""

from __future__ import annotations

import sqlite3
import tempfile
from dataclasses import asdict
from pathlib import Path
from typing import Any

import numpy as np
import soundfile as sf

from sa_app.api.serializers import serialize
from sa_core.exceptions import (
    EnrollmentValidationError,
)
from sa_core.utils.speaker_ids import generate_unique_speaker_id
from sa_speaker.enrollment import (
    analyze_gsm_folder,
    analyze_named_gsm_folder,
    write_gsm_csv_report,
)
from sa_speaker.enrollment.gsm import serialize_gsm_report


def op_enroll(
    runtime: Any,
    *,
    path: Any = None,
    paths: list | tuple | None = None,
    speaker_id: str | None = None,
    display_name: str | None = None,
    mode: str | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    enroll_paths = [Path(item) for item in (paths or [])]
    generated = False
    effective_display: str | None
    if mode == "newPerson":
        label = (display_name or speaker_id or "").strip()
        if not label:
            raise ValueError("A display name or speaker id is required in newPerson mode")
        external_id = generate_unique_speaker_id(label, runtime.repository.has_speaker)
        effective_display = label
        generated = True
    else:
        external_id = speaker_id or ""
        effective_display = display_name
    enroll_result = runtime.enrollment.enroll(external_id, enroll_paths, effective_display)
    result_payload = (
        serialize({**asdict(enroll_result), "generatedId": True})
        if generated
        else serialize(enroll_result)
    )
    return result_payload


def op_gsm_analyze(
    runtime: Any, *, directory: str | None = None, csv_output: str | None = None, **kwargs: Any
) -> dict[str, Any]:
    if directory is None:
        raise ValueError("directory is required")
    enrollment_config = runtime.config.enrollment
    if enrollment_config.gsm_use_channel_sides:
        report = analyze_gsm_folder(
            directory,
            preprocessor=runtime.enrollment.preprocessor,
            vad=runtime.enrollment.vad,
            max_correlation=enrollment_config.gsm_max_correlation,
            min_energy=enrollment_config.gsm_min_channel_energy,
        )
    else:
        report = analyze_named_gsm_folder(directory)
    if csv_output:
        csv_path = write_gsm_csv_report(report, csv_output)
    else:
        from datetime import UTC, datetime
        from pathlib import Path as P
        from uuid import uuid4

        default_csv = P(runtime.config.paths.reports) / (
            f"gsm-analysis-{datetime.now(UTC):%Y%m%d-%H%M%S}-{uuid4().hex[:6]}.csv"
        )
        default_csv.parent.mkdir(parents=True, exist_ok=True)
        csv_path = write_gsm_csv_report(report, default_csv)
    return serialize({"csv_output": str(csv_path), **serialize_gsm_report(report)})


def op_enroll_detected(
    runtime: Any,
    *,
    path: Any = None,
    speaker_label: str | None = None,
    display_name: str | None = None,
    mode: str | None = None,
    speaker_id: str | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    if path is None:
        raise ValueError("An audio path is required")
    label = speaker_label or ""
    try:
        extracted = runtime.pipeline.detected_speaker_clips(path, label)
    except KeyError as exc:
        raise EnrollmentValidationError(
            f"No speaker labelled '{label}' was found in the analysis. "
            "Re-run the analysis if the result is stale."
        ) from exc
    clips = extracted["clips"]
    if not clips:
        raise EnrollmentValidationError("The selected speaker has no audio segments")
    sample_rate = extracted["sample_rate"]
    disp = (display_name or "").strip() or None
    generated = False
    sid = ""
    with tempfile.TemporaryDirectory(prefix="sesatlas-enroll-") as temporary:
        clip_paths = [Path(temporary) / "speaker.wav"]
        sf.write(
            clip_paths[0],
            np.concatenate([np.asarray(samples, dtype=np.float32) for samples in clips]),
            sample_rate,
        )
        if mode == "existing":
            sid = speaker_id or ""
            if not sid:
                raise ValueError("speakerId is required in existing mode")
            enroll_result = runtime.enrollment.enroll(
                sid, clip_paths, disp, apply_hard_filter=False
            )
        else:
            gen_label = disp or label
            sid = generate_unique_speaker_id(gen_label, runtime.repository.has_speaker)
            enroll_result = runtime.enrollment.enroll(
                sid, clip_paths, gen_label, apply_hard_filter=False
            )
            generated = True
    response = serialize(asdict(enroll_result))
    response["generatedId"] = generated
    response["clipCount"] = len(clips)
    return response


def op_enroll_data_source(
    runtime: Any,
    *,
    source_id: str | None = None,
    payload: dict | None = None,
    progress_cb: Any = None,
    **kwargs: Any,
) -> dict[str, Any]:
    """Enroll selected speakers from a registered source (child-side)."""
    from sa_app.api.helpers import ensure_allowed_data_path
    from sa_app.api.serializers import serialize
    from sa_app.api.workflows import (
        run_enrollment_overrides,
        selected_speaker_ids,
    )
    from sa_app.data_sources import DataSourceRegistry
    from sa_speaker.enrollment import (
        enroll_batch,
        enroll_owner_batch,
        entries_from_directory,
        gsm_inventory,
        register_gsm_recordings_split,
    )

    if source_id is None:
        raise ValueError("source_id is required")
    if payload is None:
        payload = {}

    registry = DataSourceRegistry(runtime.config.paths.data_sources)
    source = registry.get(source_id)
    ensure_allowed_data_path(source["path"], runtime.config.api.allowed_data_roots)

    config = runtime.config
    enrollment = runtime.enrollment
    overrides = run_enrollment_overrides(config, source)
    if overrides is not None:
        settings, base_audio = overrides
        enrollment = enrollment.with_audio_config(base_audio, settings)

    from sa_app.api.workflows import EnrollmentRunRecorder, EnrollmentSourceContext

    recorder = EnrollmentRunRecorder(runtime.repository)
    run_settings: dict[str, Any] = {
        "audio": enrollment.preprocessor.config.model_dump(mode="json"),
        "enrollment": config.enrollment.model_dump(mode="json"),
        "extractionConfig": enrollment.extraction_config,
        "extractionFingerprint": enrollment.config_fingerprint,
    }
    source_context = EnrollmentSourceContext(
        root=Path(source["path"]),
        data_source_id=str(source["id"]),
        data_source_name=str(source.get("name") or ""),
    )

    def _checkpoint(done, total, current):
        if progress_cb:
            progress_cb(done, total, current, "")

    if source["sourceType"] == "folder" and source.get("folderLayout") == "owner":
        inventory = registry.inventory(source_id)
        available = [str(item["speakerId"]) for item in inventory]
        selected = set(selected_speaker_ids(payload, available))
        result = enroll_owner_batch(
            enrollment,
            Path(source["path"]),
            speaker_pattern=registry.speaker_pattern(source_id),
            selected_owners=selected or None,
            progress_cb=_checkpoint,
            recorder=recorder,
            source_context=source_context,
            run_settings=run_settings,
            source_kind="data_source",
            max_workers=config.api.intra_job_workers,
        )
        return serialize(result)

    if source["sourceType"] == "folder" and source.get("folderLayout") == "gsm":
        enrollment_config = config.enrollment
        if str(payload.get("gsmMode", "roles")) == "split":
            selected_phones = set()
            # _selected_gsm_phones needs the directory
            from sa_app.api.workflows import _selected_gsm_phones

            selected_phones = _selected_gsm_phones(payload, Path(source["path"]))
            reports = register_gsm_recordings_split(
                Path(source["path"]),
                enrollment,
                selected_phones=selected_phones or None,
                progress_cb=_checkpoint,
                max_workers=config.api.intra_job_workers,
            )
            return serialize(reports)

        # roles mode (default): extract customer/cc roles
        from sa_app.api.workflows import entries_from_gsm_directory, filter_entries_by_phones

        phones, _warnings = gsm_inventory(
            Path(source["path"]),
            preprocessor=enrollment.preprocessor,
            vad=enrollment.vad,
            use_channel_sides=enrollment_config.gsm_use_channel_sides,
            extract_roles=enrollment_config.gsm_extract_roles,
            max_correlation=enrollment_config.gsm_max_correlation,
            min_energy=enrollment_config.gsm_min_channel_energy,
        )
        available_phones = [str(item["phone"]) for item in phones]
        selected = set(selected_speaker_ids(payload, available_phones))
        entries = filter_entries_by_phones(
            entries_from_gsm_directory(
                Path(source["path"]),
                preprocessor=enrollment.preprocessor,
                vad=enrollment.vad,
                use_channel_sides=enrollment_config.gsm_use_channel_sides,
                extract_roles=enrollment_config.gsm_extract_roles,
                max_correlation=enrollment_config.gsm_max_correlation,
                min_energy=enrollment_config.gsm_min_channel_energy,
                customer_label=enrollment_config.gsm_customer_label,
                cc_label=enrollment_config.gsm_cc_label,
            ),
            selected,
        )
        if not entries:
            raise ValueError("No selected phone number has enrollable recordings")
        result = enroll_batch(
            enrollment,
            entries,
            source["path"],
            progress_cb=_checkpoint,
            recorder=recorder,
            source_context=source_context,
            run_settings=run_settings,
            source_kind="data_source",
            max_workers=config.api.intra_job_workers,
        )
        return serialize(result)

    # Flat folder or database source
    if source["sourceType"] == "folder":
        available = [str(i["speakerId"]) for i in registry.inventory(source_id)]
        selected = set(selected_speaker_ids(payload, available))
        entries = [
            item
            for item in entries_from_directory(
                Path(source["path"]),
                payload.get("fixedChannelIndex"),
                registry.speaker_pattern(source_id),
            )
            if item.speaker_id in selected
        ]
        if not entries:
            raise ValueError("No selected speaker has audio files in this source")
        result = enroll_batch(
            enrollment,
            entries,
            source["path"],
            progress_cb=_checkpoint,
            recorder=recorder,
            source_context=source_context,
            run_settings=run_settings,
            source_kind="data_source",
            max_workers=config.api.intra_job_workers,
        )
        return serialize(result)

    if source["sourceType"] == "database":
        available = [str(i["speakerId"]) for i in registry.inventory(source_id)]
        selected = set(selected_speaker_ids(payload, available))
        connection = sqlite3.connect(
            f"file:{Path(source['path']).resolve()}?mode=ro", uri=True, timeout=5.0
        )
        connection.row_factory = sqlite3.Row
        imported: list[dict[str, Any]] = []
        total = len(selected)
        try:
            for done, speaker_id in enumerate(sorted(selected), start=1):
                row = connection.execute(
                    """SELECT s.external_id, s.display_name, p.embedding, p.dimension,
                              p.reference_count
                       FROM speakers s JOIN speaker_profiles p ON p.speaker_id=s.id
                       WHERE s.external_id=? AND s.active=1 AND p.model_key=?""",
                    (speaker_id, runtime.embedder.model_key),
                ).fetchone()
                if row is None:
                    imported.append({"speakerId": speaker_id, "status": "INCOMPATIBLE_MODEL"})
                else:
                    embedding = np.frombuffer(row["embedding"], dtype="<f4").copy()
                    if embedding.size != int(row["dimension"]):
                        imported.append({"speakerId": speaker_id, "status": "INVALID_VECTOR"})
                    else:
                        runtime.repository.upsert_profile(
                            speaker_id,
                            row["display_name"],
                            runtime.embedder.model_key,
                            embedding,
                            int(row["reference_count"]),
                            [],
                        )
                        imported.append({"speakerId": speaker_id, "status": "ENROLLED"})
                if progress_cb:
                    progress_cb(done, total, speaker_id, "")
        finally:
            connection.close()
        enrollment.rebuild_search_index()
        enrolled = sum(item["status"] == "ENROLLED" for item in imported)
        return {
            "status": "COMPLETED" if enrolled == len(imported) else "PARTIAL",
            "totalSpeakers": len(imported),
            "enrolledCount": enrolled,
            "failedCount": len(imported) - enrolled,
            "items": imported,
        }

    raise ValueError("Enrollment is not supported for this source type")


def op_enroll_recording(
    runtime: Any,
    *,
    path: str | None = None,
    recording_id: str | None = None,
    display_name: str | None = None,
    progress_cb: Any = None,
    **kwargs: Any,
) -> dict[str, Any]:
    if not path:
        raise ValueError("path is required")
    if not recording_id:
        raise ValueError("recording_id is required")
    result = runtime.enrollment.enroll_recording(
        recording_id,
        path,
        display_name=display_name,
        progress_cb=progress_cb,
    )
    from dataclasses import asdict

    return serialize(asdict(result) if hasattr(result, "__dataclass_fields__") else result)


def op_gsm_enroll(
    runtime: Any,
    *,
    directory: str | None = None,
    payload: dict | None = None,
    progress_cb: Any = None,
    **kwargs: Any,
) -> dict[str, Any]:
    from sa_app.api.helpers import ensure_allowed_data_path
    from sa_app.api.serializers import serialize
    from sa_app.api.workflows import (
        _intra_job_workers,
        _selected_gsm_phones,
        entries_from_gsm_directory,
        filter_entries_by_phones,
    )
    from sa_speaker.enrollment import enroll_batch, register_gsm_recordings_split

    if directory is None:
        directory = str((payload or {}).get("directory", ""))
    directory = str(ensure_allowed_data_path(directory, runtime.config.api.allowed_data_roots))

    enrollment_config = runtime.config.enrollment
    split = bool((payload or {}).get("split", False))
    selected_phones = {str(item) for item in (payload or {}).get("phoneNumbers", []) if str(item)}

    def _cb(done, total, current):
        if progress_cb:
            progress_cb(done, total, current, "")

    if split:
        _selected_gsm_phones(payload or {}, Path(directory))
        reports = register_gsm_recordings_split(
            directory,
            runtime.enrollment,
            selected_phones=selected_phones or None,
            progress_cb=_cb,
            max_workers=_intra_job_workers(runtime.config.api),
        )
        return serialize(reports)

    entries = entries_from_gsm_directory(
        directory,
        preprocessor=runtime.enrollment.preprocessor,
        vad=runtime.enrollment.vad,
        use_channel_sides=enrollment_config.gsm_use_channel_sides,
        extract_roles=enrollment_config.gsm_extract_roles,
        max_correlation=enrollment_config.gsm_max_correlation,
        min_energy=enrollment_config.gsm_min_channel_energy,
        customer_label=enrollment_config.gsm_customer_label,
        cc_label=enrollment_config.gsm_cc_label,
    )
    entries = filter_entries_by_phones(entries, selected_phones)
    if not entries:
        raise ValueError("No phone number selection matches enrollable speakers")
    return serialize(
        enroll_batch(
            runtime.enrollment,
            entries,
            directory,
            progress_cb=_cb,
            max_workers=_intra_job_workers(runtime.config.api),
        )
    )


def op_enroll_batch(
    runtime: Any,
    *,
    directory: str | None = None,
    source_type: str | None = None,
    relative_paths: list | None = None,
    manifest_name: str | None = None,
    mapping_name: str | None = None,
    fixed_channel_index: int | None = None,
    progress_cb: Any = None,
    **kwargs: Any,
) -> dict[str, Any]:
    from pathlib import Path

    from sa_app.api.serializers import serialize
    from sa_app.api.workflows import (
        _intra_job_workers,
        entries_from_directory,
    )
    from sa_speaker.enrollment import (
        enroll_batch,
        entries_from_external_mapping,
        entries_from_manifest,
    )

    if not directory:
        raise ValueError("directory is required")
    root = Path(directory)

    if source_type == "directory" or source_type is None:
        entries = entries_from_directory(root, fixed_channel_index)
    else:
        if not manifest_name:
            raise ValueError("manifest_file is required when source_type is manifest")
        manifest_path = root / "batch-enrollment.csv"
        if not manifest_path.exists():
            raise ValueError("manifest file not found")
        if source_type == "external_mapping":
            if not mapping_name:
                raise ValueError("mapping_file is required for external_mapping source_type")
            mapping_path = root / "batch-identity-mapping.csv"
            if not mapping_path.exists():
                raise ValueError("mapping file not found")
            entries = entries_from_external_mapping(manifest_path, mapping_path)
        else:
            entries = entries_from_manifest(manifest_path, fixed_channel_index)
        resolved_root = root.resolve()
        if any(
            resolved_root not in audio_path.resolve().parents
            for entry in entries
            for audio_path in entry.files
        ):
            raise ValueError("Manifest audio paths must stay within the selected upload directory")
        # source name no longer needed — the child returns the serialized result

    if not entries:
        raise ValueError("No entries to enroll")

    def _cb(done, total, current):
        if progress_cb:
            progress_cb(done, total, current, "")

    result = enroll_batch(
        runtime.enrollment,
        entries,
        str(root),
        progress_cb=_cb,
        max_workers=_intra_job_workers(runtime.config.api),
    )
    return serialize(result)


OPERATIONS = {
    "enroll": op_enroll,
    "gsm_analyze": op_gsm_analyze,
    "enroll_detected": op_enroll_detected,
    "enroll_data_source": op_enroll_data_source,
    "enroll_recording": op_enroll_recording,
    "gsm_enroll": op_gsm_enroll,
    "enroll_batch": op_enroll_batch,
}
