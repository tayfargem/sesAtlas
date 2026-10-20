# ruff: noqa: D401
"""Shared analysis request contract for every analysis entry point.

The public operation vocabulary (``identify`` / ``verify`` / ``process`` /
``emotion`` / ``transcribe``) is the single task vocabulary of the analysis
surface: the allow-list, its default worker mapping and the batch-specific
``identify`` resolution all live here so the single-file data-source endpoint,
the upload batch, the data-source batch and the library-recording batch cannot
drift. Every path funnels into
:func:`sa_app.api.inference_worker.run_operation`.

``ANALYSIS_OPERATIONS`` maps a public operation to the worker operation that
fully implements that task (``identify`` => the four-metric table). Batch
endpoints run the cheaper single-metric ``identify`` unless ``all_metrics`` is
requested; the legacy single-file data-source endpoint
(``POST /v1/data-sources/{id}/process``) always returns the full table.

``ANALYSIS_OPERATION_FIELDS`` records which optional inputs each operation
actually reads, so a form can offer a control only where it changes the result.
``identify`` maps to ``identify_metrics``, which evaluates the four metrics
unconditionally and never reads ``metric``; ``emotion`` and ``transcribe`` are a
classifier and an ASR decoder and never read it either.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal, get_args

from fastapi import HTTPException

from sa_app.data_sources import AUDIO_SUFFIXES, DataSourceRegistry

#: The public matching-metric vocabulary. Every place that validates, annotates
#: or offers a metric derives from this one ``Literal`` so the form annotation,
#: the runtime allow-list and the stream-control check cannot drift.
AnalysisMetric = Literal["cosine", "l2", "hamming", "hybrid"]

ANALYSIS_METRICS: tuple[Any, ...] = (None, *get_args(AnalysisMetric))

ANALYSIS_OPERATIONS: dict[str, str] = {
    "identify": "identify_metrics",
    "verify": "verify",
    "process": "process",
    "emotion": "emotion",
    "transcribe": "transcribe",
}

#: Optional inputs each operation reads. Anything absent here is ignored by
#: :func:`sa_app.api.inference_worker.run_operation`, so offering the control
#: would promise an effect the run does not have.
ANALYSIS_OPERATION_FIELDS: dict[str, tuple[str, ...]] = {
    "identify": (),
    "verify": ("metric", "speaker_id"),
    "process": ("metric",),
    "emotion": (),
    "transcribe": (),
}


def operation_reads_field(operation: str, field: str) -> bool:
    """Whether ``operation`` passes ``field`` on to the worker."""
    return field in ANALYSIS_OPERATION_FIELDS.get(operation, ())


def batch_worker_operation(operation: str, all_metrics: bool) -> str:
    """Resolve the worker operation for one batch request.

    ``identify`` stays the single-metric analysis unless ``all_metrics`` is
    requested; every other operation maps to itself.
    """
    if operation not in ANALYSIS_OPERATIONS:
        raise HTTPException(status_code=422, detail="Unsupported operation")
    if operation == "identify" and all_metrics:
        return "identify_metrics"
    return operation


def validate_json_batch(
    payload: dict[str, Any],
) -> tuple[str, str | None, str | None, bool, dict[str, Any]]:
    """Validate one JSON batch body.

    Returns ``(operation, metric, speaker_id, all_metrics, source)`` where
    ``source`` is the source spec (``{"type": "data-source", "id": ...}`` or
    ``{"type": "library"}``). Raises ``422`` with a stable detail on every
    invalid field, mirroring the historical validation of the legacy aliases.
    """
    operation = str(payload.get("operation", "identify"))
    raw_all_metrics = payload.get("allMetrics", False)
    if isinstance(raw_all_metrics, str):
        all_metrics = raw_all_metrics.strip().lower() in ("1", "true", "yes", "on")
    else:
        all_metrics = bool(raw_all_metrics)
    batch_worker_operation(operation, all_metrics)
    metric = payload.get("metric")
    if metric not in ANALYSIS_METRICS:
        raise HTTPException(status_code=422, detail="Unsupported metric")
    speaker_id = str(payload.get("speakerId", "")).strip() or None
    if operation == "verify" and not speaker_id:
        raise HTTPException(status_code=422, detail="speakerId is required for verify")
    raw_paths = payload.get("paths")
    if not isinstance(raw_paths, list) or not raw_paths:
        raise HTTPException(status_code=422, detail="paths must be a non-empty list")
    source = payload.get("source")
    if not isinstance(source, dict) or not str(source.get("type", "")).strip():
        raise HTTPException(
            status_code=422, detail="source.type is required for JSON batch analysis"
        )
    return operation, metric, speaker_id, all_metrics, source


def resolve_batch_entries(
    source: dict[str, Any],
    raw_paths: list[Any],
    *,
    data_sources: DataSourceRegistry,
    ensure_allowed_data_path: Callable[[str | Path], Path],
    store_root: Path,
) -> list[tuple[str, Path]]:
    """Turn a JSON batch body into ``(label, path)`` audio entries.

    - ``data-source`` resolves each path relative to the registered source
      (traversal is rejected by the registry) and labels entries with their
      source-relative path, exactly the label the user was shown before
      selecting the files.
    - ``library`` resolves absolute paths under the enrollment audio store and
      labels entries with their file name.
    """
    source_type = str(source.get("type", "")).strip()
    if source_type == "data-source":
        source_id = str(source.get("id", "")).strip()
        if not source_id:
            raise HTTPException(
                status_code=422, detail="source.id is required for data-source batches"
            )
        try:
            registered = data_sources.get(source_id)
            ensure_allowed_data_path(registered["path"])
            resolved = [data_sources.resolve_audio(source_id, str(item)) for item in raw_paths]
        except KeyError as exc:
            # Unknown source id: the same condition the data-source router
            # answers with 404.
            raise HTTPException(status_code=404, detail="Data source is unavailable") from exc
        except (OSError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        root = Path(registered["path"]).resolve()
        return [(str(path.relative_to(root)).replace("\\", "/"), path) for path in resolved]
    if source_type == "library":
        library_paths: list[Path] = []
        for raw in raw_paths:
            candidate = Path(str(raw)).expanduser().resolve()
            if store_root not in candidate.parents or not candidate.is_file():
                raise HTTPException(
                    status_code=422, detail="Recording path is outside the enrollment store"
                )
            if candidate.suffix.lower() not in AUDIO_SUFFIXES:
                raise HTTPException(
                    status_code=422, detail="Recording is not a supported audio file"
                )
            library_paths.append(candidate)
        return [(path.name, path) for path in library_paths]
    raise HTTPException(status_code=422, detail="Unsupported source type")
