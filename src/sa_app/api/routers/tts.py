"""Speech-synthesis routes.

Reads runtime state from ``app.state`` rather than closing over the composition
root, matching the other routers under ``sa_app/api/routers/``. Synthesis runs in
the shared supervised inference child; the API process only validates the request
and retains the resulting WAV for playback.
"""

from __future__ import annotations

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from sa_app.api.inference_executor import InferenceRequest
from sa_app.api.runtime import run_inference, with_playback

router = APIRouter()


class SynthesizeRequest(BaseModel):
    # The non-empty check runs before the child is touched; the engine-side
    # service owns the length and control-character rules (config-driven).
    text: str = Field(min_length=1)


@router.post("/v1/synthesize")
async def synthesize(request: Request, body: SynthesizeRequest):
    state = request.app.state.service_state
    payload = await run_in_threadpool(
        run_inference,
        state,
        request.app.state.job_manager,
        InferenceRequest(operation="synthesize", path="", text=body.text),
    )
    audio_path = state.config.tts.output_directory / payload["artifacts"]["audioPath"]
    return with_playback(request.app.state.playback, payload, audio_path)
