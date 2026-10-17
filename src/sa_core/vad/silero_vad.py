import queue
import threading
from typing import Any

from sa_core.audio import vad_levelled_copy
from sa_core.config.models import VadConfig
from sa_core.exceptions import ModelUnavailableError
from sa_core.types import AudioStream, SpeechSegment, VadDetectionResult
from sa_core.utils.device import cuda_is_available

from .base import VoiceActivityDetector


class SileroVoiceActivityDetector(VoiceActivityDetector):
    def __init__(self, config: VadConfig, *, device: str = "cpu"):
        self.config = config
        self.device = device
        self._model: Any = None
        self._load_lock = threading.Lock()
        self._pool: queue.LifoQueue[Any] = queue.LifoQueue()
        self._use_cuda = False

    def _create_model(self) -> Any:
        try:
            from silero_vad import load_silero_vad
        except ImportError as exc:
            raise ModelUnavailableError(
                "Silero VAD is selected but unavailable. Install the 'vad' extra."
            ) from exc
        want_cuda = self.device == "cuda" or (self.device == "auto" and cuda_is_available())
        if want_cuda and cuda_is_available():
            try:
                model = load_silero_vad(onnx=False)
                if hasattr(model, "to"):
                    model = model.to("cuda")
                    self._use_cuda = True
                    return model
            except TypeError:
                pass
        return load_silero_vad(onnx=True)

    def _load(self) -> Any:
        if self._model is not None:
            return self._model
        with self._load_lock:
            if self._model is not None:
                return self._model
            self._model = self._create_model()
            self._pool.put(self._model)
            return self._model

    def _acquire_model(self) -> Any:
        self._load()
        try:
            return self._pool.get_nowait()
        except queue.Empty:
            return self._create_model()

    def _release_model(self, model: Any) -> None:
        if hasattr(model, "reset_states"):
            model.reset_states()
        self._pool.put(model)

    def warm_up(self) -> None:
        self._load()

    def _timestamps(self, audio: AudioStream, threshold: float) -> list[SpeechSegment]:
        try:
            import torch
            from silero_vad import get_speech_timestamps
        except ImportError as exc:
            raise ModelUnavailableError("Silero VAD dependencies are unavailable") from exc
        model = self._acquire_model()
        try:
            tensor = torch.from_numpy(audio.samples)
            if self._use_cuda and hasattr(tensor, "to"):
                tensor = tensor.to("cuda")
            timestamps = get_speech_timestamps(
                tensor,
                model,
                sampling_rate=audio.sample_rate,
                threshold=threshold,
                min_speech_duration_ms=self.config.min_speech_duration_ms,
                min_silence_duration_ms=self.config.min_silence_duration_ms,
                return_seconds=True,
            )
        finally:
            self._release_model(model)
        return [SpeechSegment(float(item["start"]), float(item["end"])) for item in timestamps]

    def detect(self, audio: AudioStream) -> list[SpeechSegment]:
        return self.detect_with_diagnostics(audio).segments

    def detect_with_diagnostics(self, audio: AudioStream) -> VadDetectionResult:
        robustness = self.config.robustness
        vad_audio, level = vad_levelled_copy(audio, robustness)
        thresholds = [self.config.threshold]
        segments = self._timestamps(vad_audio, self.config.threshold)
        retries_attempted = 0
        if not segments and robustness.enabled and not level.is_silent:
            for threshold in robustness.retry_thresholds:
                if threshold >= self.config.threshold:
                    continue
                retries_attempted += 1
                thresholds.append(threshold)
                candidate = self._timestamps(vad_audio, threshold)
                if candidate:
                    segments = candidate
                    break
        diagnostics = level.as_dict() | {
            "provider": "silero",
            "thresholds": thresholds,
            "retries_attempted": retries_attempted,
            "segment_count": len(segments),
            "reason_code": (
                "SILENT_INPUT"
                if level.is_silent
                else "NO_SPEECH_AFTER_RETRIES"
                if not segments
                else "SPEECH_DETECTED"
            ),
        }
        return VadDetectionResult(segments, diagnostics)
