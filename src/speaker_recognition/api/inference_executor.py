"""Supervise native inference so it can never kill the API worker.

Analysis endpoints used to run sherpa-onnx / onnxruntime / ctranslate2 inference
inline in the uvicorn worker. A segfault or CUDA abort inside the native stack
then terminated the whole API process mid-request — observed as
``net::ERR_EMPTY_RESPONSE`` (the worker died before it could answer).

``SubprocessExecutor`` moves that work into a supervised child process:

* the child runs ``api.inference_worker`` with a config snapshot plus the
  resolved audio path and parameters;
* the parent waits with a wall-clock budget (``api.inference_timeout_seconds``)
  and maps the outcome — result, domain error, hard crash, or timeout — onto
  typed results and exceptions;
* a dying child can only cost the current request, never the API process.

``InlineExecutor`` keeps the historical in-process behaviour for deterministic
tests and environments that cannot spawn children (``api.inference_executor:
"inline"``).
"""

from __future__ import annotations

import contextlib
import json
import os
import subprocess
import sys
import tempfile
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import speaker_recognition
from speaker_recognition.config.models import ApplicationConfig
from speaker_recognition.exceptions import (
    DiarizationError,
    EmotionAnalysisError,
    InvalidAudioError,
    ModelUnavailableError,
    NoSpeechDetectedError,
    TranscriptionError,
)
from speaker_recognition.pipeline import ApplicationServices
from speaker_recognition.resources import child_thread_env
from speaker_recognition.utils.request_context import request_id_context

from .inference_worker import run_operation


class InferenceCrashError(RuntimeError):
    """The inference worker died without a usable result (signal or bad exit)."""


class InferenceTimeoutError(RuntimeError):
    """The inference worker exceeded ``api.inference_timeout_seconds``."""


@dataclass(frozen=True, slots=True)
class InferenceRequest:
    """One analysis request handed to an ``InferenceExecutor``."""

    operation: str
    path: str
    metric: str | None = None
    speaker_id: str | None = None
    filename: str | None = None
    include_embedding: bool = False


class InferenceExecutor(ABC):
    """Runs one analysis request and returns a JSON-safe response payload."""

    @abstractmethod
    def run(self, request: InferenceRequest, *, config: ApplicationConfig) -> dict[str, Any]: ...


# Known domain errors the worker can report; anything else is treated as a crash
# (503) rather than leaking a raw internal exception to the client.
_DOMAIN_ERRORS: dict[str, type[Exception]] = {
    cls.__name__: cls
    for cls in (
        InvalidAudioError,
        NoSpeechDetectedError,
        ModelUnavailableError,
        DiarizationError,
        EmotionAnalysisError,
        TranscriptionError,
        ValueError,
        OSError,
    )
}


def _tail(text: str, lines: int = 8) -> str:
    stripped = text.strip()
    return "\n".join(stripped.splitlines()[-lines:]) if stripped else ""


def _describe_signal(signum: int) -> str:
    try:
        import signal

        return signal.Signals(signum).name
    except ValueError:
        return f"signal {signum}"


class SubprocessExecutor(InferenceExecutor):
    """Isolates one inference call in a supervised child process."""

    def __init__(
        self,
        *,
        timeout_seconds: float = 600,
        worker_command: list[str] | None = None,
        python: str | None = None,
    ) -> None:
        self.timeout_seconds = float(timeout_seconds)
        self._python = python or sys.executable
        if worker_command is None:
            worker_command = [self._python, "-m", "speaker_recognition.api.inference_worker"]
        self._worker_command = list(worker_command)

    def run(self, request: InferenceRequest, *, config: ApplicationConfig) -> dict[str, Any]:
        envelope: dict[str, Any] = {
            "requestId": request_id_context.get() or "",
            "config": config.model_dump(mode="json"),
            "operation": request.operation,
            "path": request.path,
            "metric": request.metric,
            "speakerId": request.speaker_id,
            "filename": request.filename,
            "includeEmbedding": request.include_embedding,
        }
        with tempfile.NamedTemporaryFile(
            "w", suffix=".req.json", delete=False, encoding="utf-8"
        ) as handle:
            json.dump(envelope, handle)
            request_file = handle.name
        fd, output_file = tempfile.mkstemp(suffix=".out.json")
        os.close(fd)
        try:
            proc = subprocess.Popen(
                [*self._worker_command, "--request", request_file, "--output", output_file],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                env=self._child_env(config),
            )
            try:
                _, stderr = proc.communicate(timeout=self.timeout_seconds)
            except subprocess.TimeoutExpired:
                proc.kill()
                with contextlib.suppress(subprocess.TimeoutExpired):
                    proc.communicate(timeout=5)
                raise InferenceTimeoutError(
                    f"Inference worker exceeded the {self.timeout_seconds:g}s timeout for "
                    f"{request.operation} ({request.path}); request_id={request_id_context.get()}"
                ) from None
            return self._map_outcome(proc.returncode, stderr or "", Path(output_file), request)
        finally:
            Path(request_file).unlink(missing_ok=True)
            Path(output_file).unlink(missing_ok=True)

    def _child_env(self, config: ApplicationConfig) -> dict[str, str]:
        # Prepend the directory that physically contains the speaker_recognition
        # package (src/ for editable installs, site-packages otherwise) so the
        # child resolves the worker module no matter the working directory.
        package_parent = Path(speaker_recognition.__file__).resolve().parent.parent
        env = os.environ.copy()
        existing = env.get("PYTHONPATH")
        env["PYTHONPATH"] = str(package_parent) + (os.pathsep + existing if existing else "")
        # An explicit `api.thread_budget` replaces the parent's auto-detected
        # budget; None lets the child inherit what `api/__init__.py` applied.
        env.update(child_thread_env(config.api.thread_budget))
        return env

    def _map_outcome(
        self, returncode: int, stderr: str, output_path: Path, request: InferenceRequest
    ) -> dict[str, Any]:
        if returncode < 0:
            raise InferenceCrashError(
                f"Inference worker died with {_describe_signal(-returncode)} during "
                f"{request.operation} ({request.path}); request_id={request_id_context.get()}. "
                f"stderr: {_tail(stderr)}"
            )
        if output_path.exists():
            try:
                outcome = json.loads(output_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise InferenceCrashError(
                    f"Inference worker wrote an unreadable result ({exc}) for "
                    f"{request.operation} ({request.path}); request_id={request_id_context.get()}"
                ) from exc
            if outcome.get("ok"):
                return outcome["payload"]
            self._raise_domain_error(outcome.get("error") or {}, request)
        raise InferenceCrashError(
            f"Inference worker exited with code {returncode} without a result for "
            f"{request.operation} ({request.path}); request_id={request_id_context.get()}. "
            f"stderr: {_tail(stderr)}"
        )

    def _raise_domain_error(self, error: dict[str, Any], request: InferenceRequest) -> None:
        error_type = str(error.get("type") or "")
        message = str(error.get("message") or "Inference failed")
        cls = _DOMAIN_ERRORS.get(error_type)
        if cls is None:
            raise InferenceCrashError(
                f"Inference worker failed with {error_type}: {message} during "
                f"{request.operation} ({request.path}); request_id={request_id_context.get()}"
            )
        if cls is NoSpeechDetectedError:
            raise cls(message, error.get("diagnostics") or {})
        raise cls(message)


class InlineExecutor(InferenceExecutor):
    """Runs the shared dispatch directly in the API process (tests / opt-out)."""

    def __init__(self, services: Callable[[], ApplicationServices]) -> None:
        self._services = services

    def run(self, request: InferenceRequest, *, config: ApplicationConfig) -> dict[str, Any]:
        runtime = self._services()
        return run_operation(
            request.operation,
            runtime,
            request.path,
            metric=request.metric,
            speaker_id=request.speaker_id,
            filename=request.filename,
            include_embedding=request.include_embedding,
        )


def create_inference_executor(
    config: ApplicationConfig, *, services: Callable[[], ApplicationServices]
) -> InferenceExecutor:
    """Build the executor selected by ``config.api.inference_executor``."""
    if config.api.inference_executor == "inline":
        return InlineExecutor(services)
    return SubprocessExecutor(timeout_seconds=config.api.inference_timeout_seconds)
