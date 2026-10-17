import sys
from contextlib import nullcontext
from types import SimpleNamespace

import numpy as np
import pytest

from sa_core.exceptions import ModelUnavailableError
from sa_stt import STTConfig, factory
from sa_stt.engines import (
    FasterWhisperTurkishEngine,
    NoisyWhisperTurkishEngine,
    Wav2VecTurkishEngine,
    _finite_float,
)


def test_faster_whisper_adapter_converts_generator_segments(monkeypatch, tmp_path):
    class Model:
        def __init__(self, model_id, **options):
            assert model_id == "fast-tr"
            assert options == {"device": "cpu", "compute_type": "int8"}

        def transcribe(self, audio, **options):
            assert audio == str(tmp_path / "audio.wav")
            assert options["language"] == "tr"
            return iter(
                [
                    SimpleNamespace(start=0, end=1, text=" Merhaba ", avg_logprob=-0.2),
                    SimpleNamespace(start=1, end=2, text=" dünya ", avg_logprob=None),
                ]
            ), SimpleNamespace()

    monkeypatch.setitem(sys.modules, "faster_whisper", SimpleNamespace(WhisperModel=Model))
    engine = FasterWhisperTurkishEngine("fast-tr", "cpu", "int8")

    result = engine.transcribe(tmp_path / "audio.wav")

    assert result.text == "Merhaba dünya"
    assert result.segments[0].confidence == -0.2
    assert result.segments[1].confidence is None
    assert _finite_float(float("nan")) is None
    assert _finite_float(float("inf")) is None


def test_faster_whisper_decoding_knobs_are_forwarded(monkeypatch, tmp_path):
    """STT config regression guard: language/beam/condition_on_previous_text
    reach the model instead of the previous hard-coded tr/5/True."""
    captured = {}

    class Model:
        def __init__(self, model_id, **options):
            pass

        def transcribe(self, audio, **options):
            captured.update(options)
            return iter(
                [SimpleNamespace(start=0, end=1, text=" hello ", avg_logprob=None)]
            ), SimpleNamespace()

    monkeypatch.setitem(sys.modules, "faster_whisper", SimpleNamespace(WhisperModel=Model))
    engine = FasterWhisperTurkishEngine(
        "fast-tr",
        "cpu",
        "int8",
        language="en",
        beam_size=1,
        condition_on_previous_text=False,
    )

    result = engine.transcribe(tmp_path / "audio.wav")

    assert result.text == "hello"
    assert captured["language"] == "en"
    assert captured["beam_size"] == 1
    assert captured["condition_on_previous_text"] is False


def test_wav2vec_adapter_resamples_and_decodes(monkeypatch, tmp_path):
    class Waveform:
        shape = (2, 8_000)

        def mean(self, dim, keepdim):
            assert (dim, keepdim) == (0, True)
            self.shape = (1, 8_000)
            return self

        def squeeze(self, dim):
            assert dim == 0
            return SimpleNamespace(numpy=lambda: np.zeros(16_000, dtype=np.float32))

    input_values = SimpleNamespace(to=lambda device: f"values-{device}")

    class Processor:
        @classmethod
        def from_pretrained(cls, model_id):
            assert model_id == "wav-tr"
            return cls()

        def __call__(self, samples, **options):
            assert samples.size == 16_000
            assert options["sampling_rate"] == 16_000
            return SimpleNamespace(input_values=input_values)

        def batch_decode(self, ids):
            assert ids == "ids"
            return [" MERHABA "]

    class Model:
        @classmethod
        def from_pretrained(cls, model_id):
            return cls()

        def to(self, device):
            assert device == "cpu"
            return self

        def eval(self):
            return None

        def __call__(self, values):
            assert values == "values-cpu"
            return SimpleNamespace(logits="logits")

    fake_torch = SimpleNamespace(no_grad=nullcontext, argmax=lambda logits, dim: "ids")
    fake_audio = SimpleNamespace(
        load=lambda path: (Waveform(), 8_000),
        functional=SimpleNamespace(resample=lambda waveform, old, new: waveform),
    )
    fake_transformers = SimpleNamespace(AutoModelForCTC=Model, AutoProcessor=Processor)
    monkeypatch.setitem(sys.modules, "torch", fake_torch)
    monkeypatch.setitem(sys.modules, "torchaudio", fake_audio)
    monkeypatch.setitem(sys.modules, "transformers", fake_transformers)

    result = Wav2VecTurkishEngine("wav-tr", "cpu", "int8").transcribe(tmp_path / "audio.wav")

    assert result.text == "MERHABA"
    assert result.segments[0].end_seconds == 1.0


@pytest.mark.parametrize("with_chunks", [True, False])
def test_noisy_whisper_adapter_handles_word_and_text_outputs(monkeypatch, with_chunks):
    output = {"text": " Gürültülü metin "}
    if with_chunks:
        output["chunks"] = [{"timestamp": (None, 1.5), "text": " Gürültülü "}]

    def make_pipeline(*args, **kwargs):
        assert args == ("automatic-speech-recognition",)
        assert kwargs["device"] == -1
        return lambda *call_args, **call_kwargs: output

    fake_torch = SimpleNamespace(float16="float16", float32="float32")
    monkeypatch.setitem(sys.modules, "torch", fake_torch)
    monkeypatch.setitem(sys.modules, "transformers", SimpleNamespace(pipeline=make_pipeline))

    result = NoisyWhisperTurkishEngine("noisy-tr", "cpu", "int8").transcribe("audio.wav")

    assert result.text == "Gürültülü metin"
    assert result.segments[0].start_seconds == 0.0
    assert result.segments[0].end_seconds == (1.5 if with_chunks else 0.0)


def test_faster_whisper_loads_the_model_once_across_transcriptions(monkeypatch, tmp_path):
    """Lazy-load guard: repeated transcriptions reuse one WhisperModel."""

    class CountingModel:
        instances = 0

        def __init__(self, model_id, **options):
            CountingModel.instances += 1

        def transcribe(self, audio, **options):
            return iter([SimpleNamespace(start=0, end=1, text=" merhaba ", avg_logprob=None)]), (
                SimpleNamespace()
            )

    monkeypatch.setitem(sys.modules, "faster_whisper", SimpleNamespace(WhisperModel=CountingModel))
    engine = FasterWhisperTurkishEngine("fast-tr", "cpu", "int8")
    assert CountingModel.instances == 0

    engine.transcribe(tmp_path / "a.wav")
    engine.transcribe(tmp_path / "b.wav")

    assert CountingModel.instances == 1


def test_faster_whisper_wraps_model_construction_failures(monkeypatch, tmp_path):
    """A backend that is installed but fails to load surfaces the actionable
    error on first use, not a bare backend exception."""

    class BrokenModel:
        def __init__(self, model_id, **options):
            raise RuntimeError("weights corrupted")

    monkeypatch.setitem(sys.modules, "faster_whisper", SimpleNamespace(WhisperModel=BrokenModel))
    engine = FasterWhisperTurkishEngine("fast-tr", "cpu", "int8")

    with pytest.raises(ModelUnavailableError, match="Could not load Faster-Whisper"):
        engine.transcribe(tmp_path / "audio.wav")


@pytest.mark.parametrize(
    ("engine_factory", "blocked_module"),
    [
        (lambda: FasterWhisperTurkishEngine("fast-tr", "cpu", "int8"), "faster_whisper"),
        (lambda: Wav2VecTurkishEngine("wav-tr", "cpu", "int8"), "transformers"),
        (lambda: NoisyWhisperTurkishEngine("noisy-tr", "cpu", "int8"), "transformers"),
    ],
    ids=["faster_whisper", "wav2vec2", "noisy_whisper"],
)
def test_stt_engines_construct_without_the_backend_and_fail_on_first_use(
    monkeypatch, tmp_path, engine_factory, blocked_module
):
    """Lazy-load regression guard (S3 Proposal 5 / S1-9): worker boot builds
    the engines without the heavy backends installed; the actionable
    ModelUnavailableError surfaces on the first transcription instead."""
    monkeypatch.setitem(sys.modules, blocked_module, None)
    engine = engine_factory()

    assert engine.model_name
    assert engine.device == "cpu"
    with pytest.raises(ModelUnavailableError, match="not installed"):
        engine.transcribe(tmp_path / "audio.wav")


@pytest.mark.parametrize(
    ("provider", "constructor_name"),
    [
        ("faster_whisper", "FasterWhisperTurkishEngine"),
        ("wav2vec2", "Wav2VecTurkishEngine"),
        ("noisy_whisper", "NoisyWhisperTurkishEngine"),
    ],
)
def test_factory_selects_configured_adapter(monkeypatch, tmp_path, provider, constructor_name):
    observed = []

    class Engine:
        def __init__(self, *args, **kwargs):
            observed.append((args, kwargs))

        def transcribe(self, audio, *, return_timestamps=True):
            raise AssertionError("not called")

    monkeypatch.setattr(factory, constructor_name, Engine)
    config = STTConfig(
        enabled=True,
        provider=provider,
        model="selected-model",
        device="cpu",
        output_directory=tmp_path,
    )

    service = factory.create_transcription_service(config)

    assert isinstance(service.engine, Engine)
    # The decoding knobs apply to faster_whisper only; the other providers
    # are Turkish-locked and take just the model/device/compute selection.
    expected_kwargs = (
        {"language": "tr", "beam_size": 5, "condition_on_previous_text": True}
        if provider == "faster_whisper"
        else {}
    )
    assert observed == [(("selected-model", "cpu", "int8"), expected_kwargs)]
