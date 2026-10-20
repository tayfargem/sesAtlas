"""Centralized exception-to-HTTP mapping for API."""

import errno
import sqlite3
from typing import Any, Final

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from sa_core.exceptions import (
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
    SynthesisBusyError,
    SynthesisError,
    TranscriptionError,
)

from .catalog_gate import CatalogBusyError
from .inference_executor import InferenceCrashError, InferenceTimeoutError
from .jobs import JobBusyError, JobCancelledError, JobLimitError

_ERROR_CODES_BY_STATUS: Final[dict[int, str]] = {
    400: "BAD_REQUEST",
    401: "UNAUTHORIZED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED",
    409: "CONFLICT",
    410: "GONE",
    413: "PAYLOAD_TOO_LARGE",
    415: "UNSUPPORTED_MEDIA_TYPE",
    422: "VALIDATION_ERROR",
    429: "RATE_LIMITED",
    500: "INTERNAL_SERVER_ERROR",
    501: "NOT_IMPLEMENTED",
    503: "SERVICE_UNAVAILABLE",
    504: "GATEWAY_TIMEOUT",
}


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

    @app.exception_handler(JobLimitError)
    async def job_limit_handler(_: Request, exc: JobLimitError) -> JSONResponse:
        return JSONResponse(
            status_code=429,
            content={"error": "TOO_MANY_JOBS", "detail": str(exc)},
            headers={"Retry-After": "5"},
        )

    @app.exception_handler(CatalogBusyError)
    async def catalog_busy_handler(_: Request, exc: CatalogBusyError) -> JSONResponse:
        return JSONResponse(status_code=409, content={"error": exc.code, "detail": str(exc)})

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
        elif isinstance(
            exc, SearchIndexMismatchError | EmbeddingDimensionMismatchError | SynthesisBusyError
        ):
            status = 409
        elif isinstance(
            exc,
            InvalidAudioError
            | NoSpeechDetectedError
            | EnrollmentValidationError
            | EmotionAnalysisError
            | TranscriptionError
            | SynthesisError,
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
        # Storage-level faults (disk full, read-only filesystem, fd exhaustion,
        # broken permissions on the server's own files) are the server's
        # problem even when they surface as OSError; a client retrying a valid
        # request later must see 503, not a client error.
        if exc.errno in {
            errno.EACCES,
            errno.EDQUOT,
            errno.EIO,
            errno.EMFILE,
            errno.ENFILE,
            errno.ENOSPC,
            errno.EPERM,
            errno.EROFS,
        }:
            status = 503
        else:
            status = 422
        return JSONResponse(status_code=status, content={"error": "OSError", "detail": str(exc)})

    @app.exception_handler(sqlite3.DatabaseError)
    async def db_error_handler(_: Request, exc: sqlite3.DatabaseError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"error": "DatabaseError", "detail": str(exc)})

    @app.exception_handler(RequestValidationError)
    async def request_validation_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={"error": "VALIDATION_ERROR", "detail": jsonable_encoder(exc.errors())},
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": _ERROR_CODES_BY_STATUS.get(exc.status_code, "HTTP_ERROR"),
                "detail": exc.detail,
            },
            headers=exc.headers,
        )
