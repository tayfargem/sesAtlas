"""Owner-anchored enrollment for folders that mix a speaker with other parties.

The ``flat`` layout treats every recording under a speaker's folder as that
speaker's voice. That is right when a folder holds recordings *of* one person,
and wrong when it holds recordings *involving* one person: a phone call has the
folder's owner and the other party on the same track, and enrolling the whole
file silently contaminates the reference with a second person.

This layout keeps the folder as the identity — first level is the owner, the
container below it stays transparent, exactly as ``flat`` does — and adds
separation *inside* each recording. Every recording is diarized, the persona
voiceprints are clustered across the folder, and the cluster that shows up in
the most recordings is taken to be the owner: in a folder named after one
person, that person is the only party who is present every time. The owner's
speech becomes the references; every other cluster is reported and left out.
"""

from __future__ import annotations

import re
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np

from sa_core.exceptions import EnrollmentValidationError
from sa_speaker.types import (
    BatchEnrollmentItemResult,
    BatchEnrollmentResult,
    EnrollmentSourceContext,
)

from .batch import AUDIO_EXTENSIONS
from .run_recorder import EnrollmentRunRecorder

if TYPE_CHECKING:
    from .service import EnrollmentService


def cluster_embeddings(
    embeddings: list[np.ndarray], *, similarity_threshold: float
) -> list[list[int]]:
    """Greedy agglomerative clustering of L2-normalized voiceprints.

    Personas are visited in input order; each joins the cluster whose running
    centroid is most similar to it when that similarity meets the threshold, and
    otherwise starts a new cluster. The result is a pure function of the input
    order, so the same folder always partitions the same way.
    """
    clusters: list[dict[str, Any]] = []
    for index, embedding in enumerate(embeddings):
        vector = np.asarray(embedding, dtype=np.float32)
        norm = float(np.linalg.norm(vector))
        if norm > 0:
            vector = vector / norm
        best_cluster = -1
        best_similarity = -2.0
        for position, cluster in enumerate(clusters):
            similarity = float(np.dot(vector, cluster["centroid"]))
            if similarity > best_similarity:
                best_similarity = similarity
                best_cluster = position
        if best_cluster >= 0 and best_similarity >= similarity_threshold:
            members = clusters[best_cluster]["members"]
            members.append(index)
            stacked = np.stack([_unit(embeddings[item]) for item in members])
            centroid = stacked.mean(axis=0)
            centroid_norm = float(np.linalg.norm(centroid))
            clusters[best_cluster]["centroid"] = (
                centroid / centroid_norm if centroid_norm > 0 else centroid
            )
        else:
            clusters.append({"members": [index], "centroid": vector})
    return [cluster["members"] for cluster in clusters]


def _unit(embedding: np.ndarray) -> np.ndarray:
    vector = np.asarray(embedding, dtype=np.float32)
    norm = float(np.linalg.norm(vector))
    return vector / norm if norm > 0 else vector


def select_owner_cluster(
    clusters: list[list[int]],
    file_indexes: list[int],
    speech_seconds: list[float],
) -> int:
    """Return the cluster with the strongest claim to the folder's owner.

    A folder names one person, so the owner is the party present in the most
    recordings — the constant across independent calls. Ties fall to the more
    spoken cluster and then to the earliest one, keeping the choice deterministic.
    """

    def score(members: list[int]) -> tuple[int, float, int]:
        files = {file_indexes[item] for item in members}
        return (
            len(files),
            sum(speech_seconds[item] for item in members),
            -min(members),
        )

    return max(range(len(clusters)), key=lambda position: score(clusters[position]))


def _resolve_owner(folder_name: str, pattern: re.Pattern[str] | None) -> str | None:
    if pattern is None:
        return folder_name or None
    match = pattern.match(folder_name)
    if match is None:
        return None
    owner_id = (match.group(1) or "").strip()
    return owner_id or None


def _audio_files(directory: Path) -> list[Path]:
    """Every recording under one owner folder, however deeply nested.

    The same container-transparency rule as the GSM and flat walks: a
    ``raw_wav_files``/``wav`` directory below the owner is bypassed so it never
    becomes part of the identity.
    """
    return sorted(
        path.resolve()
        for path in directory.rglob("*")
        if path.is_file() and path.suffix.lower() in AUDIO_EXTENSIONS
    )


def enroll_owner_batch(
    service: EnrollmentService,
    root: str | Path,
    *,
    speaker_pattern: re.Pattern[str] | None = None,
    selected_owners: set[str] | None = None,
    progress_cb: Callable[[int, int, str], None] | None = None,
    recorder: EnrollmentRunRecorder | None = None,
    source_context: EnrollmentSourceContext | None = None,
    run_settings: dict[str, Any] | None = None,
    source_kind: str = "data_source",
    max_workers: int | None = None,
) -> BatchEnrollmentResult:
    """Enroll every selected owner folder under the owner-anchored layout.

    Mirrors :func:`enroll_batch`: one :class:`BatchEnrollmentItemResult` per
    owner folder, a run recorded when a ``recorder`` is supplied, and a single
    index rebuild at the end. ``selected_owners`` restricts the walk to the
    folders the operator picked (the inventory lists first-level directories).
    """
    source = Path(root).resolve()
    if not source.is_dir():
        raise EnrollmentValidationError(f"Owner enrollment directory does not exist: {source}")

    folders: list[tuple[str, Path]] = []
    for directory in sorted(item for item in source.iterdir() if item.is_dir()):
        owner_id = _resolve_owner(directory.name, speaker_pattern)
        if owner_id is None:
            continue
        if selected_owners and owner_id not in selected_owners:
            continue
        folders.append((owner_id, directory))
    if not folders:
        raise EnrollmentValidationError(
            f"Owner enrollment directory has no owner subdirectories: {source}"
        )

    items: list[BatchEnrollmentItemResult] = []
    total = len(folders)
    run_id = (
        recorder.begin(
            service,
            source_kind=source_kind,
            settings=run_settings or {},
            data_source_id=source_context.data_source_id if source_context else None,
            data_source_name=source_context.data_source_name if source_context else None,
        )
        if recorder is not None
        else None
    )
    workers = (
        max(1, int(max_workers))
        if max_workers is not None
        else max(1, int(getattr(getattr(service, "config", None), "workers", 1) or 1))
    )
    progress_lock = threading.Lock()
    completed = 0

    def _run_owner(
        owner_id: str, directory: Path, files: list[Path], is_new: bool
    ) -> BatchEnrollmentItemResult:
        nonlocal completed
        with progress_lock:
            if progress_cb is not None:
                progress_cb(completed, total, owner_id)
        recordings = [
            (f"{owner_id}/{path.relative_to(directory).as_posix()}", path) for path in files
        ]
        try:
            report = service.enroll_owner_recordings(
                owner_id,
                recordings,
                display_name=owner_id,
                rebuild_index=False,
                source_context=source_context,
            )
        except EnrollmentValidationError as exc:
            item = BatchEnrollmentItemResult(
                speaker_id=owner_id,
                display_name=owner_id,
                status="FAILED",
                file_count=len(files),
                error=str(exc),
            )
            if recorder is not None and run_id is not None:
                recorder.record_speaker(
                    run_id,
                    owner_id,
                    status="FAILED",
                    is_new=False,
                    file_count=len(files),
                    speech_duration_seconds=None,
                    display_name=owner_id,
                )
            return item
        else:
            warnings = list(report.warnings)
            warnings.extend(
                f"{skip.recording_id}: {skip.reason}" for skip in report.skipped_personas
            )
            item = BatchEnrollmentItemResult(
                speaker_id=owner_id,
                display_name=owner_id,
                status=report.status,
                file_count=report.reference_count,
                speech_duration_seconds=report.speech_duration_seconds,
                warnings=warnings,
                is_new=is_new and report.status == "ENROLLED",
            )
            if recorder is not None and run_id is not None:
                recorder.record_speaker(
                    run_id,
                    owner_id,
                    status=report.status,
                    is_new=is_new and report.status == "ENROLLED",
                    file_count=report.reference_count,
                    speech_duration_seconds=report.speech_duration_seconds,
                    display_name=owner_id,
                )
                recorder.record_warnings(run_id, owner_id, warnings)
            return item
        finally:
            with progress_lock:
                completed += 1
                if progress_cb is not None:
                    progress_cb(completed, total, owner_id)

    folder_specs = [
        (owner_id, directory, _audio_files(directory), not service.has_profile(owner_id))
        for owner_id, directory in folders
    ]
    total_files = sum(len(files) for _, _, files, _ in folder_specs)

    if workers <= 1 or total <= 1:
        for owner_id, directory, files, is_new in folder_specs:
            items.append(_run_owner(owner_id, directory, files, is_new))
    else:
        with ThreadPoolExecutor(max_workers=min(total, workers)) as executor:
            futures = [
                executor.submit(_run_owner, owner_id, directory, files, is_new)
                for owner_id, directory, files, is_new in folder_specs
            ]
            items = [fut.result() for fut in futures]

    enrolled_count = sum(item.status == "ENROLLED" for item in items)
    failed_count = len(items) - enrolled_count
    status = "COMPLETED" if not failed_count else "FAILED" if not enrolled_count else "PARTIAL"
    if recorder is not None and run_id is not None:
        recorder.finish(
            run_id,
            total_speakers=len(items),
            enrolled_count=enrolled_count,
            failed_count=failed_count,
        )
    if enrolled_count and hasattr(service, "rebuild_search_index"):
        service.rebuild_search_index()
    return BatchEnrollmentResult(
        source=str(source),
        status=status,
        total_speakers=len(items),
        enrolled_count=enrolled_count,
        failed_count=failed_count,
        items=items,
        total_files=total_files,
        new_count=sum(item.status == "ENROLLED" and item.is_new for item in items),
        existing_count=sum(item.status == "ENROLLED" and not item.is_new for item in items),
    )
