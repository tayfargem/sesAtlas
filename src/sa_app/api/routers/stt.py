"""Transcription routes and artifacts.

Reads runtime state from ``app.state`` rather than closing over the
composition root, matching the other routers under ``sa_app/api/routers/``.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, File, Request, UploadFile
from starlette.concurrency import run_in_threadpool

from sa_app.api.helpers import temp_upload_file
from sa_app.api.inference_executor import InferenceRequest
from sa_app.api.runtime import run_inference, with_playback

router = APIRouter()


@router.post("/v1/transcribe")
async def transcribe(request: Request, audio_file: Annotated[UploadFile, File()]):
    state = request.app.state.service_state
    async with temp_upload_file(audio_file, state.config.api.max_upload_bytes) as path:
        payload = await run_in_threadpool(
            run_inference,
            state,
            request.app.state.job_manager,
            InferenceRequest(
                operation="transcribe",
                path=str(path),
                filename=audio_file.filename or "audio",
            ),
        )
        return with_playback(request.app.state.playback, payload, path)
