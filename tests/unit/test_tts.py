import hashlib
import json
import sys
import types
from pathlib import Path

import pytest

from sa_core.exceptions import (
    ModelUnavailableError,
    SynthesisBusyError,
    SynthesisError,
)
from sa_tts import TTSConfig, create_synthesis_service
from sa_tts.base import SynthesisResult, TurkishTTSEngine
from sa_tts.engines import AntaliaMiniEngine
from sa_tts.service import ATTRIBUTION, SynthesisService


class StubEngine(TurkishTTSEngine):
    def __init__(self, *, duration: float = 1.0, seed: int = 11, writes: bool = True):
        self.calls: list[tuple[str, Path]] = []
        self._duration = duration
        self._seed = seed
        self._writes = writes

    def synthesize(self, text: str, destination: Path) -> SynthesisResult:
        self.calls.append((text, destination))
        if self._writes:
            destination.write_bytes(b"RIFFdummy")
        return SynthesisResult(
            text=text,
            normalized_text=text.lower(),
            model_name="cloud0day3/antalia-mini",
            model_revision="rev",
            variant="fp32",
            sample_rate=48000,
            duration_seconds=self._duration,
            processing_time_seconds=0.01,
            seed=self._seed,
            steps=8,
            cfg=2.0,
            speed=0.95,
        )


def _service(tmp_path: Path, **engine_kwargs) -> tuple[SynthesisService, StubEngine]:
    engine = StubEngine(**engine_kwargs)
    return SynthesisService(engine, tmp_path / "speech", max_characters=20), engine


def test_service_writes_audio_and_labelled_metadata(tmp_path):
    service, engine = _service(tmp_path)
    result, artifacts = service.synthesize("Merhaba dünya")

    run_directory = tmp_path / "speech" / Path(artifacts["audioPath"]).parent
    assert engine.calls == [("Merhaba dünya", run_directory / "speech.wav")]
    assert result.synthetic is True
    assert result.normalized_text == "merhaba dünya"

    metadata_path = tmp_path / "speech" / artifacts["metadataPath"]
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    assert metadata["synthetic"] is True
    assert metadata["audioKind"] == "synthetic_speech"
    assert metadata["attribution"] == ATTRIBUTION
    assert metadata["result"]["duration_seconds"] == 1.0
    assert artifacts["audioPath"].endswith("/speech.wav")
    assert artifacts["metadataPath"].endswith("/result.json")


def test_service_rejects_empty_control_and_overlong_text(tmp_path):
    service, _ = _service(tmp_path)
    with pytest.raises(SynthesisError):
        service.synthesize("   ")
    with pytest.raises(SynthesisError):
        service.synthesize("bad\x00text")
    with pytest.raises(SynthesisError):
        service.synthesize("x" * 21)


def test_service_removes_run_directory_when_engine_fails(tmp_path):
    service, engine = _service(tmp_path)

    def boom(text, destination):
        raise SynthesisError("nope")

    engine.synthesize = boom  # type: ignore[method-assign]
    with pytest.raises(SynthesisError):
        service.synthesize("hello")

    store = tmp_path / "speech"
    leftovers = [p for p in store.rglob("*") if p.is_file()] if store.exists() else []
    assert leftovers == []


def test_service_rejects_concurrent_synthesis(tmp_path):
    service, engine = _service(tmp_path)

    def contend(text, destination):
        with pytest.raises(SynthesisBusyError):
            service.synthesize("second")
        return StubEngine().synthesize(text, destination)

    engine.synthesize = contend  # type: ignore[method-assign]
    service.synthesize("first")


def test_service_sweeps_expired_date_folders_only(tmp_path):
    store = tmp_path / "speech"
    (store / "2000-01-01").mkdir(parents=True)
    (store / "2000-01-01" / "old.wav").write_bytes(b"x")
    (store / "notes").mkdir()
    (store / "notes" / "keep.txt").write_text("keep", encoding="utf-8")

    service = SynthesisService(StubEngine(), store, retention_days=30)
    service.synthesize("merhaba")

    assert not (store / "2000-01-01").exists()
    assert (store / "notes" / "keep.txt").is_file()


def test_factory_rejects_disabled_config():
    with pytest.raises(ModelUnavailableError):
        create_synthesis_service(TTSConfig(enabled=False))


def test_factory_forwards_config_to_the_engine(monkeypatch):
    captured = {}

    def fake_engine(*args, **kwargs):
        captured["args"] = args
        captured["kwargs"] = kwargs
        return StubEngine()

    monkeypatch.setattr("sa_tts.factory.AntaliaMiniEngine", fake_engine)
    config = TTSConfig(
        enabled=True,
        sample_rate=24000,
        steps=4,
        seed=99,
        variant="fp16",
        model_directory=Path("/models/antalia"),
    )
    service = create_synthesis_service(config)

    assert isinstance(service, SynthesisService)
    assert captured["args"] == ("cloud0day3/antalia-mini", config.model_revision)
    assert captured["kwargs"]["sample_rate"] == 24000
    assert captured["kwargs"]["steps"] == 4
    assert captured["kwargs"]["seed"] == 99
    assert captured["kwargs"]["variant"] == "fp16"
    assert captured["kwargs"]["model_directory"] == Path("/models/antalia")


def _fake_antalia(monkeypatch, *, duration=1.0, seed=7, writes=True):
    calls: dict = {}

    class FakeAntalia:
        def __init__(self, model=None, **kwargs):
            calls["model"] = model
            calls["init"] = kwargs

        def say(self, text, path=None, **kwargs):
            calls["say"] = {"text": text, "path": path, "kwargs": kwargs}
            if path is not None and writes:
                Path(path).write_bytes(b"RIFFdummy")
            return types.SimpleNamespace(sample_rate=48000, duration=duration, seed=seed)

        @staticmethod
        def normalize(text):
            return text.lower()

    fake = types.SimpleNamespace(Antalia=FakeAntalia)
    monkeypatch.setitem(sys.modules, "antalia_mini", fake)
    return calls


def test_engine_uses_local_release_directory(monkeypatch, tmp_path):
    calls = _fake_antalia(monkeypatch)
    release = tmp_path / "release"
    release.mkdir()
    engine = AntaliaMiniEngine(
        "cloud0day3/antalia-mini",
        "8a795287",
        model_directory=release,
        device_preference="cpu",
    )
    result = engine.synthesize("MERHABA", tmp_path / "out.wav")

    assert calls["model"] == release
    assert calls["init"]["revision"] is None
    assert calls["init"]["device"] == "cpu"
    assert result.normalized_text == "merhaba"
    assert result.sample_rate == 48000
    assert result.seed == 7
    assert result.model_revision == "8a795287"


def test_engine_pins_revision_for_hub_model(monkeypatch, tmp_path):
    calls = _fake_antalia(monkeypatch)
    engine = AntaliaMiniEngine("cloud0day3/antalia-mini", "pinned", device_preference="auto")
    engine.synthesize("merhaba", tmp_path / "out.wav")

    assert calls["model"] == "cloud0day3/antalia-mini"
    assert calls["init"]["revision"] == "pinned"
    # "auto" is left to the package so it can also pick MPS.
    assert calls["init"]["device"] is None


def test_engine_reports_missing_backend(monkeypatch, tmp_path):
    """Lazy-load regression guard: the engine constructs without the backend
    installed and surfaces the actionable error on first synthesis."""
    monkeypatch.setitem(sys.modules, "antalia_mini", None)
    engine = AntaliaMiniEngine("cloud0day3/antalia-mini", "rev")

    with pytest.raises(ModelUnavailableError, match="not installed"):
        engine.synthesize("merhaba", tmp_path / "out.wav")


def test_engine_turns_empty_output_into_domain_error(monkeypatch, tmp_path):
    _fake_antalia(monkeypatch, writes=False)
    engine = AntaliaMiniEngine("cloud0day3/antalia-mini", "rev")
    with pytest.raises(SynthesisError, match="produced no audio"):
        engine.synthesize("!!!", tmp_path / "out.wav")


def _model_tree(tmp_path: Path, manifest: dict) -> Path:
    """A shared downloaded tree: ``models/antalia_mini/release`` plus manifest."""
    models = tmp_path / "models"
    release = models / "antalia_mini" / "release"
    release.mkdir(parents=True)
    (release / "acoustic.safetensors").write_bytes(b"weights")
    (models / "model-manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return release


def _matching_entry() -> dict:
    return {
        "source": "cloud0day3/antalia-mini",
        "revision": "8a795287",
        "root": "antalia_mini/release",
        "files": {"acoustic.safetensors": hashlib.sha256(b"weights").hexdigest()},
    }


def test_engine_verifies_local_model_cache_against_the_manifest(monkeypatch, tmp_path):
    """A local release directory matching the generated manifest loads normally."""
    _fake_antalia(monkeypatch)
    release = _model_tree(tmp_path, {"antalia_mini": _matching_entry()})

    engine = AntaliaMiniEngine("cloud0day3/antalia-mini", "8a795287", model_directory=release)

    assert engine.model_revision == "8a795287"


def test_engine_rejects_local_tree_missing_from_the_manifest(monkeypatch, tmp_path):
    """A manifest without the provider entry fails with the actionable error
    instead of an opaque package load failure (raised on first use)."""
    _fake_antalia(monkeypatch)
    release = _model_tree(tmp_path, {"campplus": {"root": "campplus", "files": {}}})

    engine = AntaliaMiniEngine("cloud0day3/antalia-mini", "8a795287", model_directory=release)

    with pytest.raises(
        ModelUnavailableError, match="no entry for selected provider 'antalia_mini'"
    ):
        engine.synthesize("merhaba", tmp_path / "out.wav")


def test_engine_rejects_checksum_mismatch_in_local_tree(monkeypatch, tmp_path):
    """A partial or damaged download fails the checksum verification (raised
    on first use)."""
    _fake_antalia(monkeypatch)
    entry = _matching_entry()
    entry["files"]["acoustic.safetensors"] = "0" * 64
    release = _model_tree(tmp_path, {"antalia_mini": entry})

    engine = AntaliaMiniEngine("cloud0day3/antalia-mini", "8a795287", model_directory=release)

    with pytest.raises(ModelUnavailableError, match="checksum mismatch"):
        engine.synthesize("merhaba", tmp_path / "out.wav")


def test_engine_wraps_model_construction_failures(monkeypatch, tmp_path):
    """An installed backend that fails to load surfaces the actionable error
    on first use, not a bare package exception."""

    class BrokenAntalia:
        def __init__(self, model=None, **kwargs):
            raise RuntimeError("weights corrupted")

    monkeypatch.setitem(sys.modules, "antalia_mini", types.SimpleNamespace(Antalia=BrokenAntalia))
    engine = AntaliaMiniEngine("cloud0day3/antalia-mini", "rev")

    with pytest.raises(ModelUnavailableError, match="Could not load Antalia-2 Mini"):
        engine.synthesize("merhaba", tmp_path / "out.wav")


def test_engine_constructs_without_the_backend_and_loads_it_once(monkeypatch, tmp_path):
    """Lazy-load regression guard: construction never touches the backend, and
    repeated syntheses reuse one loaded model instance."""

    class CountingAntalia:
        instances = 0

        def __init__(self, model=None, **kwargs):
            CountingAntalia.instances += 1

        def say(self, text, path=None, **kwargs):
            if path is not None:
                Path(path).write_bytes(b"RIFFdummy")
            return types.SimpleNamespace(sample_rate=48000, duration=1.0, seed=7)

        @staticmethod
        def normalize(text):
            return text.lower()

    monkeypatch.setitem(sys.modules, "antalia_mini", types.SimpleNamespace(Antalia=CountingAntalia))
    engine = AntaliaMiniEngine("cloud0day3/antalia-mini", "rev", device_preference="cpu")
    assert CountingAntalia.instances == 0

    engine.synthesize("merhaba", tmp_path / "first.wav")
    engine.synthesize("dünya", tmp_path / "second.wav")

    assert CountingAntalia.instances == 1
