"""Unit tests for the inference worker's newline-JSON protocol.

Spawns the real ``sa_app.api.inference_worker`` module with the deterministic
fake-provider configuration, so the serve loop, the error envelopes, EOF
shutdown and edge-case inputs are exercised end to end without model weights.
"""

from __future__ import annotations

import contextlib
import io
import json
import queue
import subprocess
import sys
import threading
from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pytest
import soundfile as sf

from sa_app.api import inference_worker as worker_module
from sa_core.exceptions import ModelUnavailableError


class _WorkerProcess:
    """Spawned worker with a timed reader thread (blocking reads cannot be
    timed out on Windows, the same constraint the executor's reader solves)."""

    def __init__(self, config, tmp_path: Path) -> None:
        snapshot = tmp_path / "worker.config.json"
        snapshot.write_text(
            json.dumps({"requestId": "unit-worker", "config": config.model_dump(mode="json")}),
            encoding="utf-8",
        )
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "sa_app.api.inference_worker", "--config", str(snapshot)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
        )
        self._lines: queue.Queue[str | None] = queue.Queue()
        self._reader = threading.Thread(target=self._drain, daemon=True)
        self._reader.start()

    def _drain(self) -> None:
        assert self.proc.stdout is not None
        for line in self.proc.stdout:
            self._lines.put(line)
        self._lines.put(None)

    def send(self, line: str) -> None:
        assert self.proc.stdin is not None
        self.proc.stdin.write(line + "\n")
        self.proc.stdin.flush()

    def response(self, timeout: float = 90.0) -> dict:
        try:
            line = self._lines.get(timeout=timeout)
        except queue.Empty:
            raise AssertionError(f"worker produced no response in {timeout:g}s") from None
        if line is None:
            stderr = self._stderr_tail()
            raise AssertionError(f"worker died before answering; stderr tail:\n{stderr}")
        return json.loads(line)

    def _stderr_tail(self) -> str:
        assert self.proc.stderr is not None
        try:
            return "\n".join(self.proc.stderr.read().splitlines()[-15:])
        except OSError:
            return ""

    def close(self, timeout: float = 30.0) -> int:
        assert self.proc.stdin is not None
        with contextlib.suppress(OSError):
            self.proc.stdin.close()
        try:
            return self.proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            return self.proc.wait(timeout=10)


@pytest.fixture
def worker(demo_config, tmp_path: Path) -> _WorkerProcess:
    proc = _WorkerProcess(demo_config, tmp_path)
    yield proc
    if proc.proc.poll() is None:
        proc.close()


def test_worker_serves_protocol_until_stdin_eof(worker, tone_factory):
    audio = tone_factory("protocol-tone.wav", 300, duration=0.5)

    # Empty and whitespace-only lines are skipped without any response.
    worker.send("")
    worker.send("   ")

    # Malformed JSON maps to an error envelope; the loop keeps serving.
    worker.send("not json at all")
    malformed = worker.response()
    assert malformed["ok"] is False
    assert malformed["error"]["type"] == "JSONDecodeError"

    # A real identify round trip against the empty catalog.
    worker.send(json.dumps({"requestId": "r1", "operation": "identify", "path": str(audio)}))
    first = worker.response()
    assert first["ok"] is True
    assert first["payload"]["decision"] == "UNKNOWN"
    assert first["payload"]["identity"] is None

    # The same warm worker answers a second request with the same payload.
    worker.send(json.dumps({"requestId": "r2", "operation": "identify", "path": str(audio)}))
    second = worker.response()
    assert second["ok"] is True
    assert second["payload"]["similarity"] == first["payload"]["similarity"]

    # An unsupported operation reports a typed error instead of dying.
    worker.send(json.dumps({"requestId": "r3", "operation": "nope", "path": str(audio)}))
    unsupported = worker.response()
    assert unsupported["ok"] is False
    assert unsupported["error"]["type"] == "ValueError"
    assert "Unsupported operation" in unsupported["error"]["message"]


def test_worker_answers_typed_error_for_single_sample_audio(worker, tmp_path):
    """A one-sample file is degenerate input, never a hang or a crash."""
    tiny = tmp_path / "single-sample.wav"
    sf.write(tiny, np.zeros(1, dtype=np.float32), 16000)

    worker.send(json.dumps({"requestId": "r1", "operation": "identify", "path": str(tiny)}))
    outcome = worker.response()
    assert outcome["ok"] is False
    assert isinstance(outcome["error"]["type"], str)

    # The worker is still alive and serving after the degenerate input.
    worker.send(json.dumps({"requestId": "r2", "operation": "identify", "path": str(tiny)}))
    again = worker.response()
    assert again["ok"] is False
    assert again["error"]["type"] == outcome["error"]["type"]


def test_worker_exits_cleanly_on_stdin_eof(demo_config, tmp_path):
    proc = _WorkerProcess(demo_config, tmp_path)
    exit_code = proc.close()
    assert exit_code == 0


def test_protocol_channel_isolation_moves_stray_stdout_writes_to_stderr():
    """S1-1 regression guard: fd 1 is the protocol pipe, so a library (funasr)
    printing to stdout used to corrupt the newline-JSON protocol. After
    isolation, raw fd-1 writes and Python prints must land on stderr while
    the protocol handle keeps the pipe clean."""
    code = (
        "from sa_app.api.inference_worker import isolate_protocol_channel\n"
        "import os\n"
        "protocol = isolate_protocol_channel()\n"
        "os.write(1, b'stray-native-print\\n')\n"
        "print('stray-python-print')\n"
        "protocol.write('{\"ok\": true}\\n')\n"
        "protocol.flush()\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0
    assert proc.stdout.strip() == '{"ok": true}'
    assert "stray-native-print" in proc.stderr
    assert "stray-python-print" in proc.stderr


def test_worker_boot_failure_reports_domain_error_not_crash(monkeypatch, demo_config, tmp_path):
    """S1-4 regression guard: a boot failure (for example an unavailable model
    backend) is reported through the protocol channel as a typed error, so the
    parent maps it to its real status code instead of 503 INFERENCE_CRASH."""
    snapshot = tmp_path / "boot.config.json"
    snapshot.write_text(
        json.dumps({"requestId": "boot", "config": demo_config.model_dump(mode="json")}),
        encoding="utf-8",
    )
    lines: list[str] = []

    class _Protocol:
        def write(self, text: str) -> None:
            lines.append(text)

        def flush(self) -> None:
            pass

    def _fail(config):  # type: ignore[no-untyped-def]
        raise ModelUnavailableError("CUDA was selected, but the runtime cannot use it")

    monkeypatch.setattr(worker_module, "isolate_protocol_channel", lambda: _Protocol())
    monkeypatch.setattr(worker_module, "create_services", _fail)
    monkeypatch.setattr("sys.stdin", io.StringIO(""))
    exit_code = worker_module.main(["--config", str(snapshot)])

    assert exit_code == 1
    outcome = json.loads(lines[0])
    assert outcome["ok"] is False
    assert outcome["error"]["type"] == "ModelUnavailableError"
    assert "CUDA" in outcome["error"]["message"]


def test_json_default_types():
    assert worker_module._json_default(np.int64(42)) == 42
    assert isinstance(worker_module._json_default(np.int64(42)), int)
    assert worker_module._json_default(np.float32(3.14)) == pytest.approx(3.14)
    assert isinstance(worker_module._json_default(np.float32(3.14)), float)
    assert worker_module._json_default(np.array([1, 2, 3])) == [1, 2, 3]

    class Unserializable:
        pass

    with pytest.raises(TypeError, match="not JSON serializable"):
        worker_module._json_default(Unserializable())


def test_error_envelope_custom_attributes():
    class CustomError(Exception):
        diagnostics = {"key": "val"}
        code = "ERR_CUSTOM"
        reason = "test_reason"

    env = worker_module._error_envelope(CustomError("custom error message"))
    assert env["ok"] is False
    assert env["error"]["type"] == "CustomError"
    assert env["error"]["message"] == "custom error message"
    assert env["error"]["diagnostics"] == {"key": "val"}
    assert env["error"]["code"] == "ERR_CUSTOM"
    assert env["error"]["reason"] == "test_reason"


def test_serve_one_emits_progress_via_protocol(monkeypatch):
    class FakeProtocol:
        def __init__(self):
            self.lines: list[str] = []

        def write(self, s: str):
            self.lines.append(s)

        def flush(self):
            pass

    protocol = FakeProtocol()

    def fake_run_operation(*args, **kwargs):
        progress_cb = kwargs.get("progress_cb")
        if progress_cb:
            progress_cb(1, 2, "item1", "diarizing")
        return {"result": "success"}

    monkeypatch.setattr(worker_module, "run_operation", fake_run_operation)
    line = json.dumps({"operation": "diarize", "path": "test.wav", "requestId": "req1"})
    res = worker_module._serve_one(MagicMock(), line, protocol)

    assert res["ok"] is True
    assert res["payload"] == {"result": "success"}
    assert len(protocol.lines) == 1
    progress_data = json.loads(protocol.lines[0])
    assert progress_data["__progress__"] is True
    assert progress_data["done"] == 1
    assert progress_data["total"] == 2
    assert progress_data["current"] == "item1"
    assert progress_data["phase"] == "diarizing"
