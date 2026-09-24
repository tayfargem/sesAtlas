"""Centralized exception-to-HTTP mapping for API."""

import sqlite3
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from speaker_recognition.exceptions import (
    AudioSkippedError,
    DiarizationError,
    EmbeddingDimensionMismatchError,
    EmotionAnalysisError,
    EnrollmentValidationError,
    InvalidAudioError,
    ModelUnavailableError,
    NoSpeechDetectedError,
    SearchIndexMismatchError,
    SpeakerNotFoundError,
    SpeakerRecognitionError,
    TranscriptionError,
)

from .inference_executor import InferenceCrashError, InferenceTimeoutError
from .jobs import JobBusyError, JobCancelledError


def register_handlers(app: FastAPI) -> None:
    @app.exception_handler(InferenceCrashError)
    async def inference_crash_handler(_: Request, exc: InferenceCrashError) -> JSONResponse:
        return JSONResponse(
            status_code=503,
            content={"error": "INFERENCE_CRASH", "detail": str(exc)},
        )

    @app.exception_handler(InferenceTimeoutError)
    async def inference_timeout_handler(_: Request, exc: InferenceTimeoutError) -> JSONResponse:
        return JSONResponse(
            status_code=504,
            content={"error": "INFERENCE_TIMEOUT", "detail": str(exc)},
        )

    @app.exception_handler(JobBusyError)
    async def job_busy_handler(_: Request, exc: JobBusyError) -> JSONResponse:
        return JSONResponse(status_code=409, content={"error": "JOB_BUSY", "detail": str(exc)})

    @app.exception_handler(JobCancelledError)
    async def job_cancelled_handler(_: Request, exc: JobCancelledError) -> JSONResponse:
        return JSONResponse(status_code=409, content={"error": "JOB_CANCELLED", "detail": str(exc)})

    @app.exception_handler(AudioSkippedError)
    async def audio_skipped_handler(_: Request, exc: AudioSkippedError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={"error": "SKIPPED", "code": exc.code, "detail": str(exc)},
        )

    @app.exception_handler(SpeakerRecognitionError)
    async def domain_error_handler(_: Request, exc: SpeakerRecognitionError) -> JSONResponse:
        if isinstance(exc, SpeakerNotFoundError):
            status = 404
        elif isinstance(exc, ModelUnavailableError | DiarizationError):
            status = 503
        elif isinstance(exc, SearchIndexMismatchError | EmbeddingDimensionMismatchError):
            status = 409
        elif isinstance(
            exc,
            InvalidAudioError
            | NoSpeechDetectedError
            | EnrollmentValidationError
            | EmotionAnalysisError
            | TranscriptionError,
        ):
            status = 422
        else:
            status = 400
        content: dict[str, Any] = {"error": type(exc).__name__, "detail": str(exc)}
        if isinstance(exc, NoSpeechDetectedError) and exc.diagnostics:
            content["diagnostics"] = exc.diagnostics
        return JSONResponse(status_code=status, content=content)

    @app.exception_handler(ValueError)
    async def value_error_handler(_: Request, exc: ValueError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"error": "ValueError", "detail": str(exc)})

    @app.exception_handler(OSError)
    async def os_error_handler(_: Request, exc: OSError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"error": "OSError", "detail": str(exc)})

    @app.exception_handler(sqlite3.DatabaseError)
    async def db_error_handler(_: Request, exc: sqlite3.DatabaseError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"error": "DatabaseError", "detail": str(exc)})
