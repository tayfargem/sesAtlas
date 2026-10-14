"""Each engine must import with the heavy backends blocked.

The engines are advertised as usable on their own: `sa_stt` and `sa_emotion`
with only `sa_core` plus numpy/soundfile, `sa_speaker` headless without FastAPI,
uvicorn, Jinja2 or NiceGUI. That promise is only true while the optional
runtimes stay lazily imported, so this test imports every engine in a
subprocess where `sys.meta_path` raises `ImportError` for each heavy backend.
An import that succeeds proves the engine's package surface never reaches for
torch, onnxruntime, sherpa-onnx, faster-whisper, funasr, faiss or the web
frameworks at import time.

Packages that do not exist yet are skipped; the split lands in phases.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[2] / "src"

BLOCKED = (
    "torch",
    "torchaudio",
    "onnxruntime",
    "sherpa_onnx",
    "faster_whisper",
    "funasr",
    "modelscope",
    "faiss",
    "speechbrain",
    "transformers",
    "silero_vad",
    "antalia_mini",
    "cmudict",
    "fastapi",
    "uvicorn",
    "jinja2",
    "nicegui",
    "starlette",
)

ENGINES = ("sa_stt", "sa_emotion", "sa_speaker", "sa_tts")

PREAMBLE = f"""
import sys

BLOCKED = {BLOCKED!r}


class _BlockedFinder:
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split(".")[0] in BLOCKED:
            raise ImportError(f"{{fullname}} is blocked by the engine isolation test")
        return None


sys.meta_path.insert(0, _BlockedFinder())
"""


def _import_engine(engine: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-c", f"{PREAMBLE}\nimport {engine}\nprint({engine}.__name__)\n"],
        capture_output=True,
        text=True,
        cwd=SRC.parent,
        timeout=300,
    )


@pytest.mark.parametrize("engine", ENGINES)
def test_engine_imports_without_heavy_backends(engine: str) -> None:
    if not (SRC / engine).is_dir():
        pytest.skip(f"{engine} does not exist yet")
    result = _import_engine(engine)
    assert result.returncode == 0, (
        f"import {engine} failed with the heavy backends blocked:\n{result.stderr}"
    )
    assert engine in result.stdout


def test_core_imports_without_heavy_backends() -> None:
    result = _import_engine("sa_core")
    assert result.returncode == 0, f"import sa_core failed:\n{result.stderr}"
