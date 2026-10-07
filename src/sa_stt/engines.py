from pathlib import Path
from time import perf_counter
from typing import Any, cast

from sa_core.exceptions import ModelUnavailableError, TranscriptionError
from sa_core.utils.device import resolve_device

from .base import STTResult, TranscriptSegment, TurkishSTTEngine


class FasterWhisperTurkishEngine(TurkishSTTEngine):
    def __init__(
        self,
        model_id: str,
        device_preference: str,
        compute_type: str,
        *,
        language: str = "tr",
        beam_size: int = 5,
        condition_on_previous_text: bool = True,
    ):
        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:
            raise ModelUnavailableError(
                "Faster-Whisper is not installed. Install it with: "
                "python -m pip install -e '.[stt]'"
            ) from exc
        device = resolve_device(device_preference)  # type: ignore[arg-type]
        self.device = device
        try:
            self._model = WhisperModel(model_id, device=device, compute_type=compute_type)
        except Exception as exc:
            raise ModelUnavailableError(
                f"Could not load Faster-Whisper model {model_id}: {exc}"
            ) from exc
        self.model_name = model_id
        self._decoding = {
            "language": language,
            "beam_size": beam_size,
            "condition_on_previous_text": condition_on_previous_text,
        }

    def transcribe(self, audio: str | Path, *, return_timestamps: bool = True) -> STTResult:
        started = perf_counter()
        try:
            raw_segments, _ = self._model.transcribe(
                str(audio),
                word_timestamps=return_timestamps,
                **self._decoding,
            )
            segments = [
                TranscriptSegment(
                    float(item.start),
                    float(item.end),
                    str(item.text).strip(),
                    _finite_float(getattr(item, "avg_logprob", None)),
                )
                for item in raw_segments
            ]
        except Exception as exc:
            raise TranscriptionError(f"Faster-Whisper transcription failed: {exc}") from exc
        return _result(segments, self.model_name, started)


class Wav2VecTurkishEngine(TurkishSTTEngine):
    def __init__(self, model_id: str, device_preference: str, _: str):
        try:
            import torch
            from transformers import AutoModelForCTC, AutoProcessor
        except ImportError as exc:
            raise ModelUnavailableError(
                "Wav2Vec STT dependencies are not installed. Install them with: "
                "python -m pip install -e '.[stt-wav2vec]'"
            ) from exc
        self._torch = torch
        self.device = resolve_device(device_preference)  # type: ignore[arg-type]
        try:
            self._processor = AutoProcessor.from_pretrained(model_id)
            self._model = AutoModelForCTC.from_pretrained(model_id).to(self.device)
            self._model.eval()
        except Exception as exc:
            raise ModelUnavailableError(f"Could not load Wav2Vec model {model_id}: {exc}") from exc
        self.model_name = model_id

    def transcribe(self, audio: str | Path, *, return_timestamps: bool = True) -> STTResult:
        del return_timestamps
        started = perf_counter()
        try:
            import torchaudio

            waveform, sample_rate = torchaudio.load(str(audio))
            if waveform.shape[0] > 1:
                waveform = waveform.mean(dim=0, keepdim=True)
            if sample_rate != 16_000:
                waveform = torchaudio.functional.resample(waveform, sample_rate, 16_000)
            samples = waveform.squeeze(0).numpy()
            inputs = self._processor(samples, sampling_rate=16_000, return_tensors="pt")
            with self._torch.no_grad():
                logits = self._model(inputs.input_values.to(self.device)).logits
            text = self._processor.batch_decode(self._torch.argmax(logits, dim=-1))[0].strip()
            duration = float(samples.size / 16_000)
        except Exception as exc:
            raise TranscriptionError(f"Wav2Vec transcription failed: {exc}") from exc
        return _result([TranscriptSegment(0.0, duration, text)], self.model_name, started)


class NoisyWhisperTurkishEngine(TurkishSTTEngine):
    def __init__(self, model_id: str, device_preference: str, _: str):
        try:
            import torch
            from transformers import pipeline
        except ImportError as exc:
            raise ModelUnavailableError(
                "Noisy Whisper dependencies are not installed. Install them with: "
                "python -m pip install -e '.[stt-noisy]'"
            ) from exc
        device = resolve_device(device_preference)  # type: ignore[arg-type]
        try:
            self._pipeline = pipeline(
                "automatic-speech-recognition",
                model=model_id,
                device=0 if device == "cuda" else -1,
                torch_dtype=torch.float16 if device == "cuda" else torch.float32,
            )
        except Exception as exc:
            raise ModelUnavailableError(
                f"Could not load noisy Whisper model {model_id}: {exc}"
            ) from exc
        self.model_name = model_id

    def transcribe(self, audio: str | Path, *, return_timestamps: bool = True) -> STTResult:
        started = perf_counter()
        try:
            output = cast(
                dict[str, Any],
                self._pipeline(
                    str(audio),
                    return_timestamps="word" if return_timestamps else False,
                    generate_kwargs={"language": "turkish", "task": "transcribe"},
                ),
            )
            text = str(output.get("text", "")).strip()
            segments = [
                TranscriptSegment(
                    float((item.get("timestamp") or (0.0, 0.0))[0] or 0.0),
                    float((item.get("timestamp") or (0.0, 0.0))[1] or 0.0),
                    str(item.get("text", "")).strip(),
                )
                for item in output.get("chunks", [])
            ]
            if not segments:
                segments = [TranscriptSegment(0.0, 0.0, text)]
        except Exception as exc:
            raise TranscriptionError(f"Noisy Whisper transcription failed: {exc}") from exc
        return _result(segments, self.model_name, started, text=text)


def _finite_float(value: Any) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed == parsed and abs(parsed) != float("inf") else None


def _result(
    segments: list[TranscriptSegment], model_name: str, started: float, *, text: str | None = None
) -> STTResult:
    joined = text if text is not None else " ".join(item.text for item in segments)
    return STTResult(
        text=joined.strip(),
        segments=segments,
        processing_time_seconds=round(perf_counter() - started, 3),
        model_name=model_name,
    )
