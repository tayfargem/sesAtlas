from speaker_recognition.config.models import VadConfig
from speaker_recognition.domain.models import AudioStream, SpeechSegment
from speaker_recognition.exceptions import ModelUnavailableError

from .base import VoiceActivityDetector


class SileroVoiceActivityDetector(VoiceActivityDetector):
    def __init__(self, config: VadConfig):
        self.config = config
        self._model = None

    def _load(self):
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

    def detect(self, audio: AudioStream) -> list[SpeechSegment]:
        try:
            import torch
            from silero_vad import get_speech_timestamps
        except ImportError as exc:
            raise ModelUnavailableError("Silero VAD dependencies are unavailable") from exc
        timestamps = get_speech_timestamps(
            torch.from_numpy(audio.samples),
            self._load(),
            sampling_rate=audio.sample_rate,
            threshold=self.config.threshold,
            min_speech_duration_ms=self.config.min_speech_duration_ms,
            min_silence_duration_ms=self.config.min_silence_duration_ms,
            return_seconds=True,
        )
        return [SpeechSegment(float(item["start"]), float(item["end"])) for item in timestamps]
