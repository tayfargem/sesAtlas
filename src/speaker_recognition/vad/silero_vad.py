import threading

from speaker_recognition.audio import vad_levelled_copy
from speaker_recognition.config.models import VadConfig
from speaker_recognition.domain.models import AudioStream, SpeechSegment, VadDetectionResult
from speaker_recognition.exceptions import ModelUnavailableError

from .base import VoiceActivityDetector


class SileroVoiceActivityDetector(VoiceActivityDetector):
    def __init__(self, config: VadConfig):
        self.config = config
        self._model = None
        self._load_lock = threading.Lock()

    def _load(self):
        if self._model is not None:
            return self._model
        with self._load_lock:
            if self._model is not None:
                return self._model
            try:
                from silero_vad import load_silero_vad
            except ImportError as exc:
                raise ModelUnavailableError(
                    "Silero VAD is selected but unavailable. Install the 'vad' extra."
                ) from exc
            self._model = load_silero_vad(onnx=True)
            return self._model

    def warm_up(self) -> None:
        self._load()

    def _timestamps(self, audio: AudioStream, threshold: float) -> list[SpeechSegment]:
        try:
            import torch
            from silero_vad import get_speech_timestamps
        except ImportError as exc:
            raise ModelUnavailableError("Silero VAD dependencies are unavailable") from exc
        timestamps = get_speech_timestamps(
            torch.from_numpy(audio.samples),
            self._load(),
            sampling_rate=audio.sample_rate,
            threshold=threshold,
            min_speech_duration_ms=self.config.min_speech_duration_ms,
            min_silence_duration_ms=self.config.min_silence_duration_ms,
            return_seconds=True,
        )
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
