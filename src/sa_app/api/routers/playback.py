"""Playback retention and token serving for analyzed audio.

Reads the playback store from ``app.state`` rather than closing over the
composition root, matching the other routers under ``sa_app/api/routers/``.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse

from sa_app.api.helpers import temp_upload_file
from sa_app.api.playback import audio_media_type

router = APIRouter()


@router.post("/v1/playback/retain")
async def retain_playback(request: Request, audio_file: Annotated[UploadFile, File()]):
    state = request.app.state.service_state
    async with temp_upload_file(audio_file, state.config.api.max_upload_bytes) as path:
        token = request.app.state.playback.retain(path)
        return {"status": "RETAINED", "playbackToken": token}


@router.get("/v1/playback/{token}")
def serve_playback(request: Request, token: str):
    try:
        path = request.app.state.playback.resolve(token)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Playback is expired or missing") from exc
    return FileResponse(
        path,
        media_type=audio_media_type(path.suffix),
        headers={"Accept-Ranges": "bytes"},
    )
