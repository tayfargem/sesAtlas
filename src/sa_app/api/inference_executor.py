"""Supervise native inference so it can never kill the API worker.

Analysis endpoints used to run sherpa-onnx / onnxruntime / ctranslate2 inference
inline in the uvicorn worker. A segfault or CUDA abort inside the native stack
then terminated the whole API process mid-request — observed as
``net::ERR_EMPTY_RESPONSE`` (the worker died before it could answer).

``SubprocessExecutor`` moves that work into a supervised child process:

* the child runs ``api.inference_worker`` with a config snapshot and then
  serves newline-delimited JSON requests on stdin, answering with
  newline-delimited JSON outcomes on stdout;
* the parent keeps ONE warm child alive across requests, so a model load is
  paid once per worker lifetime instead of once per request;
* a config change (``/v1/config/apply``) or an idle period recycles the child,
  so stale models never serve requests and resident memory stays bounded;
* the parent waits for each answer with a wall-clock budget
  (``api.inference_timeout_seconds``) and maps the outcome — result, domain
  error, hard crash, or timeout — onto typed results and exceptions;
* a dying child can only cost the current request, never the API process, and
  the next request spawns a replacement.

``InlineExecutor`` keeps the historical in-process behaviour for deterministic
tests and environments that cannot spawn children (``api.inference_executor:
"inline"``).
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
import time
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import sa_app
import sa_core.exceptions
from sa_app.config.assembly import ApplicationConfig
from sa_app.orchestration.services import ApplicationServices
from sa_app.resources import child_thread_env
from sa_core.exceptions import (
    NoSpeechDetectedError,
    SpeakerRecognitionError,
)
from sa_core.utils.request_context import request_id_context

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
    text: str | None = None


class InferenceExecutor(ABC):
    """Runs one analysis request and returns a JSON-safe response payload."""

    @abstractmethod
    def run(self, request: InferenceRequest, *, config: ApplicationConfig) -> dict[str, Any]: ...


# Known domain errors the worker can report; anything else is treated as a crash
# (503) rather than leaking a raw internal exception to the client. Every
# SpeakerRecognitionError subclass is registered by walking sa_core.exceptions,
# so a new domain error is mapped automatically instead of silently becoming a
# false INFERENCE_CRASH that recycles a healthy worker.
_DOMAIN_ERRORS: dict[str, type[Exception]] = {
    cls.__name__: cls
    for cls in vars(sa_core.exceptions).values()
    if isinstance(cls, type)
    and issubclass(cls, SpeakerRecognitionError)
    and cls.__module__ == "sa_core.exceptions"
}
_DOMAIN_ERRORS.update({"ValueError": ValueError, "OSError": OSError})


def _tail(text: str, lines: int = 8) -> str:
    stripped = text.strip()
    return "\n".join(stripped.splitlines()[-lines:]) if stripped else ""


def _describe_signal(signum: int) -> str:
    try:
        import signal

        return signal.Signals(signum).name
    except ValueError:
        return f"signal {signum}"


def _describe_exit(returncode: int) -> str:
    if returncode < 0:
        return _describe_signal(-returncode)
    return f"exit code {returncode}"


def _child_env(config: ApplicationConfig) -> dict[str, str]:
    # Prepend the directory that physically contains the sa_app package
    # (src/ for editable installs, site-packages otherwise) so the child
    # resolves the worker module no matter the working directory.
    package_parent = Path(sa_app.__file__).resolve().parent.parent
    env = os.environ.copy()
    existing = env.get("PYTHONPATH")
    env["PYTHONPATH"] = str(package_parent) + (os.pathsep + existing if existing else "")
    # An explicit `api.thread_budget` replaces the parent's auto-detected
    # budget; None lets the child inherit what `api/__init__.py` applied.
    env.update(child_thread_env(config.api.thread_budget))
    return env


def _config_fingerprint(config: ApplicationConfig) -> str:
    encoded = json.dumps(config.model_dump(mode="json"), sort_keys=True)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _raise_domain_error(error: dict[str, Any], request: InferenceRequest) -> None:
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
    raised = cls(message)
    # Typed attributes the worker serializes alongside the message; absent on
    # errors that never carry them.
    for attribute in ("diagnostics", "code", "reason"):
        value = error.get(attribute)
        if value is not None:
            setattr(raised, attribute, value)
    raise raised


class _WarmWorker:
    """One live child serving newline-JSON requests against a config snapshot.

    A reader thread moves stdout lines into a queue because a blocking read
    cannot be timed out on Windows; EOF becomes a ``None`` sentinel that marks
    the worker dead. stderr lands in a temp file whose tail is reported when
    the child dies.
    """

    def __init__(self, worker_command: list[str], config: ApplicationConfig):
        self._command = tuple(worker_command)
        self._fingerprint = _config_fingerprint(config)
        with tempfile.NamedTemporaryFile(
            "w", suffix=".config.json", delete=False, encoding="utf-8"
        ) as handle:
            json.dump(
                {
                    "requestId": request_id_context.get() or "",
                    "config": config.model_dump(mode="json"),
                },
                handle,
            )
            self._config_file = Path(handle.name)
        # Lives for the worker's whole lifetime and is closed in shutdown().
        self._stderr = tempfile.TemporaryFile(  # noqa: SIM115 - long-lived by design
            mode="w+", encoding="utf-8", errors="replace"
        )
        self._proc = subprocess.Popen(
            [*worker_command, "--config", str(self._config_file)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=self._stderr,
            text=True,
            encoding="utf-8",
            env=_child_env(config),
        )
        self._responses: queue.Queue[str | None] = queue.Queue()
        self._lock = threading.RLock()
        self._dead = False
        self.last_used = time.monotonic()
        self._reader = threading.Thread(target=self._drain_stdout, daemon=True)
        self._reader.start()

    @property
    def alive(self) -> bool:
        return not self._dead

    @property
    def command(self) -> tuple[str, ...]:
        return self._command

    @property
    def fingerprint(self) -> str:
        return self._fingerprint

    def idle_for(self) -> float:
        return time.monotonic() - self.last_used

    def _drain_stdout(self) -> None:
        try:
            assert self._proc.stdout is not None
            for line in self._proc.stdout:
                self._responses.put(line)
        finally:
            self._dead = True
            self._responses.put(None)

    def _stderr_tail(self) -> str:
        try:
            self._stderr.seek(0)
            return _tail(self._stderr.read() or "")
        except OSError:  # pragma: no cover - stderr already closed
            return ""

    def run(self, request: InferenceRequest, *, timeout_seconds: float) -> dict[str, Any]:
        with self._lock:
            envelope = {
                "requestId": request_id_context.get() or "",
                "operation": request.operation,
                "path": request.path,
                "metric": request.metric,
                "speakerId": request.speaker_id,
                "filename": request.filename,
                "includeEmbedding": request.include_embedding,
                "text": request.text,
            }
            try:
                assert self._proc.stdin is not None
                self._proc.stdin.write(json.dumps(envelope) + "\n")
                self._proc.stdin.flush()
            except (BrokenPipeError, OSError):
                returncode = self._wait_exit()
                raise InferenceCrashError(
                    f"Inference worker died with {_describe_exit(returncode)} before serving "
                    f"{request.operation} ({request.path}); "
                    f"request_id={request_id_context.get()}. stderr: {self._stderr_tail()}"
                ) from None
            try:
                response = self._responses.get(timeout=timeout_seconds)
            except queue.Empty:
                self.kill()
                raise InferenceTimeoutError(
                    f"Inference worker exceeded the {timeout_seconds:g}s timeout for "
                    f"{request.operation} ({request.path}); request_id={request_id_context.get()}"
                ) from None
            self.last_used = time.monotonic()
            if response is None:
                returncode = self._wait_exit()
                raise InferenceCrashError(
                    f"Inference worker died with {_describe_exit(returncode)} during "
                    f"{request.operation} ({request.path}); "
                    f"request_id={request_id_context.get()}. stderr: {self._stderr_tail()}"
                )
            outcome = json.loads(response)
            if outcome.get("ok"):
                return outcome["payload"]
            _raise_domain_error(outcome.get("error") or {}, request)
            raise AssertionError("unreachable")  # pragma: no cover - _raise_domain_error raises

    def _wait_exit(self) -> int:
        try:
            return self._proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self._proc.kill()
            return self._proc.wait(timeout=5)

    def kill(self) -> None:
        """Kill the child and reap it.

        Reaping here (not only in ``shutdown``) keeps the invariant local: a
        killed worker never lingers as a zombie even when the pool has already
        moved on to a replacement.
        """
        self._proc.kill()
        with contextlib.suppress(subprocess.TimeoutExpired):  # pragma: no cover
            self._proc.wait(timeout=5)

    def shutdown(self) -> None:
        """Stop the child and drop its artifacts; safe to call more than once."""
        try:
            if self._proc.stdin is not None:
                self._proc.stdin.close()
        except OSError:
            pass
        try:
            self._proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self._proc.kill()
            with contextlib.suppress(subprocess.TimeoutExpired):  # pragma: no cover
                self._proc.wait(timeout=5)
        with contextlib.suppress(OSError):
            self._stderr.close()
        self._config_file.unlink(missing_ok=True)


_pool_lock = threading.RLock()
_pool: _WarmWorker | None = None


def _warm_run(
    request: InferenceRequest,
    *,
    config: ApplicationConfig,
    timeout_seconds: float,
    worker_command: list[str],
    idle_seconds: float,
) -> dict[str, Any]:
    """Serve one request through the process-wide warm child, recycling it when
    the command, the config, or the idle budget demands a fresh worker."""
    global _pool
    fingerprint = _config_fingerprint(config)
    command = tuple(worker_command)
    for _ in range(2):
        with _pool_lock:
            if _pool is not None and (
                not _pool.alive
                or _pool.command != command
                or _pool.fingerprint != fingerprint
                or _pool.idle_for() >= idle_seconds
            ):
                _pool.shutdown()
                _pool = None
            if _pool is None:
                _pool = _WarmWorker(worker_command, config)
            worker = _pool
        if worker.alive:
            try:
                return worker.run(request, timeout_seconds=timeout_seconds)
            except (InferenceCrashError, InferenceTimeoutError):
                with _pool_lock:
                    if _pool is worker:
                        _pool.shutdown()
                        _pool = None
                raise
        else:
            with _pool_lock:
                if _pool is worker:
                    _pool.shutdown()
                    _pool = None
    raise InferenceCrashError(
        f"Inference worker kept dying before serving {request.operation} "
        f"({request.path}); request_id={request_id_context.get()}"
    )


def shutdown_inference_pool() -> None:
    """Stop the warm child; called when the API process winds down."""
    global _pool
    with _pool_lock:
        worker = _pool
        _pool = None
    if worker is not None:
        worker.shutdown()


class SubprocessExecutor(InferenceExecutor):
    """Serves requests through the process-wide warm supervised child."""

    def __init__(
        self,
        *,
        timeout_seconds: float = 600,
        worker_command: list[str] | None = None,
        python: str | None = None,
        idle_seconds: float = 900,
    ) -> None:
        self.timeout_seconds = float(timeout_seconds)
        self.idle_seconds = float(idle_seconds)
        self._python = python or sys.executable
        if worker_command is None:
            worker_command = [self._python, "-m", "sa_app.api.inference_worker"]
        self._worker_command = list(worker_command)

    def run(self, request: InferenceRequest, *, config: ApplicationConfig) -> dict[str, Any]:
        return _warm_run(
            request,
            config=config,
            timeout_seconds=self.timeout_seconds,
            worker_command=self._worker_command,
            idle_seconds=self.idle_seconds,
        )

    def _child_env(self, config: ApplicationConfig) -> dict[str, str]:
        return _child_env(config)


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
            text=request.text,
        )


def create_inference_executor(
    config: ApplicationConfig, *, services: Callable[[], ApplicationServices]
) -> InferenceExecutor:
    """Build the executor selected by ``config.api.inference_executor``."""
    if config.api.inference_executor == "inline":
        return InlineExecutor(services)
    return SubprocessExecutor(
        timeout_seconds=config.api.inference_timeout_seconds,
        idle_seconds=config.api.inference_worker_idle_seconds,
    )
