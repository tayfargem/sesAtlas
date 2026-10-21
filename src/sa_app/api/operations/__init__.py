"""Per-family operation dispatch for the inference executor.

``run_operation`` is the thin entry point: it validates the audio path and
delegates to the function registered for ``operation`` in :data:`OPERATIONS`.
Each family module owns the operations it implements; adding a new operation
means adding a function and registering it here, never editing a long
``if`` chain.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from . import analysis, enrollment, synthesis

OPERATIONS: dict[str, Any] = {}
OPERATIONS.update(analysis.OPERATIONS)
OPERATIONS.update(enrollment.OPERATIONS)
OPERATIONS.update(synthesis.OPERATIONS)


def run_operation(
    operation: str,
    runtime: Any,
    path: str | Path | None = None,
    *,
    metric: str | None = None,
    speaker_id: str | None = None,
    filename: str | None = None,
    include_embedding: bool = False,
    text: str | None = None,
    paths: list[str] | tuple[str, ...] | None = None,
    display_name: str | None = None,
    mode: str | None = None,
    speaker_label: str | None = None,
    directory: str | None = None,
    csv_output: str | None = None,
    source_id: str | None = None,
    payload: dict[str, Any] | None = None,
    recording_id: str | None = None,
    source_type: str | None = None,
    manifest_name: str | None = None,
    mapping_name: str | None = None,
    fixed_channel_index: int | None = None,
    channel_mode: str | None = None,
    include_emotion: bool | None = None,
    progress_cb: Any = None,
    **kwargs: Any,
) -> dict[str, Any]:
    """Run one analysis operation and return a JSON-safe response payload.

    Shared by the inline executor (in-process) and the subprocess worker so both
    modes produce byte-for-byte identical payloads.
    """
    if isinstance(path, str):
        path = Path(path)
    fn = OPERATIONS.get(operation)
    if fn is None:
        raise ValueError(f"Unsupported operation: {operation}")
    return fn(
        runtime,
        path=path,
        metric=metric,
        speaker_id=speaker_id,
        filename=filename,
        include_embedding=include_embedding,
        text=text,
        paths=paths,
        display_name=display_name,
        mode=mode,
        speaker_label=speaker_label,
        directory=directory,
        csv_output=csv_output,
        source_id=source_id,
        payload=payload,
        recording_id=recording_id,
        source_type=source_type,
        manifest_name=manifest_name,
        mapping_name=mapping_name,
        fixed_channel_index=fixed_channel_index,
        channel_mode=channel_mode,
        include_emotion=include_emotion,
        progress_cb=progress_cb,
        **kwargs,
    )
