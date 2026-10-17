"""Shared long-running workflows for JSON endpoints and the server-rendered UI.

The API has two presentation surfaces: JSON clients and the Jinja operator UI.
This module keeps their source enrollment and source-file analysis behavior in
one place so a UI submission cannot drift from the established ``/v1/*``
contracts. It deliberately contains no FastAPI route definitions; callers own
HTTP parsing and durable-job lifecycle.
"""

from __future__ import annotations

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import quote, urlencode

import numpy as np

from sa_app.audio_duration import DurationProbe
from sa_app.config.assembly import ApplicationConfig
from sa_app.data_sources import DataSourceRegistry, folder_inventory
from sa_app.orchestration.services import ApplicationServices
from sa_app.record_filters import run_enrollment_overrides
from sa_core.exceptions import SpeakerRecognitionError
from sa_speaker.enrollment import (
    EnrollmentRunRecorder,
    enroll_batch,
    enroll_owner_batch,
    entries_from_directory,
    entries_from_gsm_directory,
    filter_entries_by_phones,
    gsm_inventory,
    register_gsm_recordings_split,
)
from sa_speaker.types import EnrollmentSourceContext

from .analysis import ANALYSIS_OPERATIONS
from .helpers import ensure_allowed_data_path, selected_speaker_ids
from .inference_executor import (
    InferenceCrashError,
    InferenceRequest,
    InferenceTimeoutError,
    create_inference_executor,
)
from .jobs import JobHandle, JobManager
from .runtime import execute_request
from .serializers import serialize

if TYPE_CHECKING:
    from sa_app.api.app import ServiceState


def _checkpoint_update(handle: JobHandle, done: int, total: int, current: str) -> None:
    """Update a counted phase and honor pause/stop at each item boundary."""

    handle.checkpoint()
    handle.update(done=done, total=total, current=current)


def _checkpoint_advance(handle: JobHandle, done: int, total: int, current: str) -> None:
    """Honor pause/stop at each item boundary before moving the counter on."""

    handle.checkpoint()
    handle.advance(current=current)


def _intra_job_workers(api_config: Any) -> int:
    """The intra-job parallelism knob the one-page settings screen edits.

    Every job kind resolves its worker count through here — enrollment,
    analysis and benchmark runs alike — so the setting actually reaches them.
    The ``getattr`` default keeps the job-runner test doubles, which carry no
    full config tree, working.
    """
    return max(1, int(getattr(api_config, "intra_job_workers", 1) or 1))


def _gsm_phone_names(root: Path) -> list[str]:
    """Return the phone-folder names used by the source enrollment UI."""

    return sorted(item.name for item in root.iterdir() if item.is_dir())


def _selected_gsm_phones(payload: dict[str, Any], root: Path) -> set[str]:
    """Resolve the shared selection contract for split GSM enrollment.

    The UI sends ``selection``/``speakerIds`` just like the regular folder
    source. Older API callers may omit ``selection`` and provide ``speakerIds``
    (or ``phoneNumbers``) as an explicit split filter, so retain that form.
    """

    available = _gsm_phone_names(root)
    if "selection" not in payload:
        legacy_values = payload.get("phoneNumbers") or payload.get("speakerIds") or []
        if isinstance(legacy_values, str):
            legacy_values = [legacy_values]
        return {str(item) for item in legacy_values if str(item)}
    return set(selected_speaker_ids(payload, available))


#: How many audio files the analyze screen offers in its picker. A native select
#: cannot be searched, so the cap keeps the page usable; the count it reached is
#: returned with the choices so the caller can say when it truncated.
AUDIO_CHOICE_LIMIT = 1000


def source_audio_choices(
    registry: DataSourceRegistry,
    source_id: str,
    *,
    limit: int | None = None,
    probe: DurationProbe | None = None,
) -> tuple[list[dict[str, Any]], int]:
    """Return safe, source-relative audio choices for a folder source.

    Only relative paths are returned to templates. The registry resolves each
    choice again at execution time, so changing or replacing a file between
    page render and submission cannot escape the configured source root.

    Returns the choices and the source's total file count, which exceeds
    ``len(choices)`` when the limit truncated the list. A caller rendering a
    picker needs that difference to say so: a silently shortened list looks like
    a source that has no other recordings.

    ``limit`` defaults to :data:`AUDIO_CHOICE_LIMIT`, read at call time so the
    cap stays a single tunable value. ``probe`` adds a per-file duration to each
    choice for pickers that show it; only the listed choices are probed, so the
    cost follows the rendered list rather than the whole source.
    """

    effective_limit = AUDIO_CHOICE_LIMIT if limit is None else limit
    source = registry.get(source_id)
    if source["sourceType"] != "folder":
        return [], 0
    root = Path(source["path"])
    inventory = folder_inventory(root, registry.speaker_pattern(source_id))
    choices: list[dict[str, Any]] = []
    total = 0
    for item in inventory:
        speaker_id = str(item.get("speakerId", ""))
        for relative_path in item.get("files", []):
            total += 1
            if len(choices) >= effective_limit:
                continue
            choices.append(
                {
                    "relativePath": str(relative_path),
                    "speakerId": speaker_id,
                    "fileName": Path(str(relative_path)).name,
                    "durationSeconds": (
                        probe.duration(root / str(relative_path)) if probe is not None else None
                    ),
                }
            )
    return choices, total


def enroll_data_source(
    runtime: ApplicationServices,
    registry: DataSourceRegistry,
    config: ApplicationConfig,
    source_id: str,
    payload: dict[str, Any],
    handle: JobHandle,
) -> dict[str, Any]:
    """Enroll selected speakers from a registered source.

    The function is the single implementation used by the JSON source-enroll
    endpoint and by the UI's background submission. It updates ``handle`` at
    the same phase boundaries as the existing batch services and returns a
    JSON-safe result suitable for a durable job snapshot. A record-filter quick
    set saved on the source is honored by the run-scoped enrollment clone built
    from it, so the JSON API and the UI inherit per-source filters alike.
    """

    source = registry.get(source_id)
    ensure_allowed_data_path(source["path"], config.api.allowed_data_roots)

    enrollment = runtime.enrollment
    overrides = run_enrollment_overrides(config, source)
    if overrides is not None:
        settings, base_audio = overrides
        enrollment = enrollment.with_audio_config(base_audio, settings)

    # The settings the run actually applies, resolved: the source's saved record
    # filters folded through the effective audio config. This is what the run
    # recorder stores, so reading the live configuration back would record
    # settings the run never used.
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

    if source["sourceType"] == "folder" and source.get("folderLayout") == "owner":
        inventory = registry.inventory(source_id)
        available = [str(item["speakerId"]) for item in inventory]
        selected = set(selected_speaker_ids(payload, available))
        return serialize(
            enroll_owner_batch(
                enrollment,
                Path(source["path"]),
                speaker_pattern=registry.speaker_pattern(source_id),
                selected_owners=selected or None,
                progress_cb=lambda done, total, current: _checkpoint_update(
                    handle, done, total, current
                ),
                recorder=recorder,
                source_context=source_context,
                run_settings=run_settings,
                source_kind="data_source",
                max_workers=_intra_job_workers(config.api),
            )
        )

    if source["sourceType"] == "folder" and source.get("folderLayout") == "gsm":
        enrollment_config = config.enrollment
        if str(payload.get("gsmMode", "roles")) == "split":
            selected_phones = _selected_gsm_phones(payload, Path(source["path"]))
            reports = register_gsm_recordings_split(
                Path(source["path"]),
                enrollment,
                selected_phones=selected_phones or None,
                progress_cb=lambda done, total, current: _checkpoint_update(
                    handle, done, total, current
                ),
                max_workers=_intra_job_workers(config.api),
            )
            return serialize(reports)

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
        handle.update(done=0, total=len(entries), current="Kayıt başlatılıyor…", phase="enroll")
        return serialize(
            enroll_batch(
                enrollment,
                entries,
                source["path"],
                progress_cb=lambda done, total, current: _checkpoint_update(
                    handle, done, total, current
                ),
                recorder=recorder,
                source_context=source_context,
                run_settings=run_settings,
                source_kind="data_source",
                max_workers=_intra_job_workers(config.api),
            )
        )

    inventory = registry.inventory(source_id)
    available = [str(item["speakerId"]) for item in inventory]
    selected = set(selected_speaker_ids(payload, available))
    if source["sourceType"] == "folder":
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
        handle.update(done=0, total=len(entries), current="Kayıt başlatılıyor…", phase="enroll")
        return serialize(
            enroll_batch(
                enrollment,
                entries,
                source["path"],
                progress_cb=lambda done, total, current: _checkpoint_update(
                    handle, done, total, current
                ),
                recorder=recorder,
                source_context=source_context,
                run_settings=run_settings,
                source_kind="data_source",
                max_workers=_intra_job_workers(config.api),
            )
        )

    if source["sourceType"] != "database":
        raise ValueError("Enrollment is not supported for this source type")

    connection = sqlite3.connect(
        f"file:{Path(source['path']).resolve()}?mode=ro", uri=True, timeout=5.0
    )
    connection.row_factory = sqlite3.Row
    imported: list[dict[str, Any]] = []
    handle.update(total=len(selected), current="Veritabanından içe aktarılıyor…")
    try:
        for speaker_id in sorted(selected):
            handle.checkpoint()
            try:
                row = connection.execute(
                    """SELECT s.external_id, s.display_name, p.embedding, p.dimension,
                              p.reference_count
                       FROM speakers s JOIN speaker_profiles p ON p.speaker_id=s.id
                       WHERE s.external_id=? AND s.active=1 AND p.model_key=?""",
                    (speaker_id, runtime.embedder.model_key),
                ).fetchone()
                if row is None:
                    imported.append({"speakerId": speaker_id, "status": "INCOMPATIBLE_MODEL"})
                    continue
                embedding = np.frombuffer(row["embedding"], dtype="<f4").copy()
                if embedding.size != int(row["dimension"]):
                    imported.append({"speakerId": speaker_id, "status": "INVALID_VECTOR"})
                    continue
                runtime.repository.upsert_profile(
                    speaker_id,
                    row["display_name"],
                    runtime.embedder.model_key,
                    embedding,
                    int(row["reference_count"]),
                    [],
                )
                imported.append({"speakerId": speaker_id, "status": "ENROLLED"})
            finally:
                handle.advance(current=speaker_id)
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


def run_gsm_enroll(
    config: ApplicationConfig,
    runtime: ApplicationServices,
    payload: dict[str, Any],
    handle: JobHandle,
) -> Any:
    """Enroll speakers from a GSM phone-number folder tree.

    The single implementation behind ``POST /v1/enrollment/gsm-enroll`` and
    its JSON re-run: the caller owns job lifecycle and HTTP error mapping,
    this only runs the work and raises domain errors. ``payload`` holds the
    raw request values (``directory``/``split``/``phoneNumbers``).
    """

    directory = ensure_allowed_data_path(
        str(payload.get("directory", "")), config.api.allowed_data_roots
    )
    enrollment_config = config.enrollment
    split = bool(payload.get("split", False))
    selected_phones = {str(item) for item in payload.get("phoneNumbers", []) if str(item)}
    if split:
        reports = register_gsm_recordings_split(
            directory,
            runtime.enrollment,
            selected_phones=selected_phones or None,
            progress_cb=partial(_checkpoint_update, handle),
            max_workers=_intra_job_workers(config.api),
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
    handle.update(done=0, total=len(entries), current="Kayıt başlatılıyor…", phase="enroll")
    return serialize(
        enroll_batch(
            runtime.enrollment,
            entries,
            directory,
            progress_cb=partial(_checkpoint_advance, handle),
            max_workers=_intra_job_workers(config.api),
        )
    )


def run_analysis_batch(
    state: ServiceState,
    handle: JobHandle,
    entries: list[tuple[str, Path]],
    operation: str,
    *,
    speaker_id: str | None = None,
    metric: str | None = None,
    audio_url_prefix: str | None = None,
    max_workers: int | None = None,
) -> dict[str, Any]:
    """Run one operation over many audio files under a shared job handle.

    Entries are ``(label, path)`` pairs; the label is the file name/relative
    path shown in the UI. A per-file failure (invalid audio, worker crash or
    timeout, missing model) becomes an ``ERROR`` row instead of aborting the
    batch. A user stop surfaces as ``409 JOB_CANCELLED`` at the next
    :meth:`JobHandle.checkpoint`. The batch loop runs the executor directly
    so it can checkpoint between files instead of claiming the analysis slot
    once per file like :func:`run_inference`. ``audio_url_prefix``, when the
    source can serve its own files, turns each label into the playable URL
    the progress card offers for the file under processing.
    """
    handle.claim_ownership()
    workers = (
        max(1, int(max_workers))
        if max_workers is not None
        else _intra_job_workers(getattr(getattr(state, "config", None), "api", None))
    )

    def _run_entry(label: str, path: Path) -> dict[str, Any]:
        handle.checkpoint()
        audio_url = f"{audio_url_prefix}{quote(label)}" if audio_url_prefix else None
        # Set before the call, so the progress card names (and can play) the
        # file currently being processed rather than the previous one.
        handle.update(current=label, audio_url=audio_url)
        item: dict[str, Any] = {"file": label, "path": str(path), "sourcePath": label}
        try:
            payload = execute_request(
                state,
                InferenceRequest(
                    operation=operation,
                    path=str(path),
                    metric=metric,
                    speaker_id=speaker_id,
                    filename=path.name,
                ),
            )
            item.update({"status": "COMPLETED", **payload})
        except (
            SpeakerRecognitionError,
            InferenceCrashError,
            InferenceTimeoutError,
            ValueError,
            OSError,
        ) as exc:
            handle.advance(current=label, error=True)
            item["status"] = "ERROR"
            item["error"] = str(exc)
        else:
            handle.advance(current=label)
        return item

    if workers <= 1 or len(entries) <= 1:
        results = [_run_entry(label, path) for label, path in entries]
    else:
        with ThreadPoolExecutor(max_workers=min(len(entries), workers)) as executor:
            futures = [executor.submit(_run_entry, label, path) for label, path in entries]
            results = [fut.result() for fut in futures]

    completed = sum(1 for item in results if item["status"] == "COMPLETED")
    return {
        "total": len(results),
        "completed": completed,
        "failed": len(results) - completed,
        "results": results,
    }


def begin_analysis_batch(job_manager: JobManager, entries: list[tuple[str, Path]]) -> JobHandle:
    return job_manager.begin(
        "analysis",
        len(entries),
        "Sesler analiz ediliyor…",
        phase="analyze",
        controllable=True,
        job_class="shared",
    )


def safe_ui_result(
    value: Any,
    *,
    source_id: str,
    relative_path: str,
    include_audio_url: bool = True,
) -> Any:
    """Remove server filesystem paths before a result enters an HTML job view."""

    path_keys = {
        "file",
        "path",
        "source",
        "sourcepath",
        "source_path",
        "filepath",
        "textpath",
        "metadatapath",
    }

    def clean(item: Any, key: str | None = None) -> Any:
        if isinstance(item, dict):
            return {
                str(child_key): clean(child_value, str(child_key).lower())
                for child_key, child_value in item.items()
            }
        if isinstance(item, list):
            return [clean(child, key) for child in item]
        if key is not None and (key in path_keys or key.endswith("path")) and isinstance(item, str):
            return item.replace("\\", "/").rsplit("/", 1)[-1]
        return item

    cleaned = clean(value)
    if include_audio_url and isinstance(cleaned, dict):
        cleaned["audioUrl"] = (
            f"/v1/data-sources/{source_id}/audio?{urlencode({'path': relative_path})}"
        )
    return cleaned


def analyze_data_source_file(
    runtime: ApplicationServices,
    registry: DataSourceRegistry,
    config: ApplicationConfig,
    source_id: str,
    relative_path: str,
    *,
    operation: str = "identify",
    metric: str | None = None,
    speaker_id: str | None = None,
    handle: JobHandle | None = None,
) -> dict[str, Any]:
    """Run one analysis operation against a registered source-relative file."""

    if operation not in ANALYSIS_OPERATIONS:
        raise ValueError("Unsupported operation")
    source = registry.get(source_id)
    ensure_allowed_data_path(source["path"], config.api.allowed_data_roots)
    path = registry.resolve_audio(source_id, relative_path)
    effective_speaker = str(speaker_id or "").strip() or None
    if operation == "verify" and not effective_speaker:
        raise ValueError("speakerId is required for verify")
    request = InferenceRequest(
        operation=ANALYSIS_OPERATIONS[operation],
        path=str(path),
        metric=metric,
        speaker_id=effective_speaker,
        filename=path.name,
    )
    executor = create_inference_executor(config, services=lambda: runtime)
    if handle is not None:
        handle.checkpoint()
        handle.update(
            done=0,
            total=1,
            current=f"{operation} · {Path(relative_path).name}",
            phase="analyze",
            # The source serves its own files, so the progress card can offer
            # a listen control for the recording under processing.
            audio_url=f"/v1/data-sources/{source_id}/audio?{urlencode({'path': relative_path})}",
        )
    result = executor.run(request, config=config)
    if handle is not None:
        handle.advance(current=Path(relative_path).name)
    return result
