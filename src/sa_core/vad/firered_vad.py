import threading
from typing import Any

import numpy as np

from sa_core.audio import vad_levelled_copy
from sa_core.config.models import VadConfig
from sa_core.exceptions import ModelUnavailableError
from sa_core.types import AudioStream, SpeechSegment, VadDetectionResult
from sa_core.utils.device import cuda_is_available

from .base import VoiceActivityDetector

#: FireRedVAD runs on a fixed 16 kHz fbank front-end; ``AudioFeat.extract`` asserts it.
_REQUIRED_SAMPLE_RATE = 16_000
#: The DFSMN model emits one probability per 10 ms frame, so durations map onto frames
#: at ten frames per hundred milliseconds.
_FRAME_SHIFT_MS = 10.0


class FireRedVoiceActivityDetector(VoiceActivityDetector):
    """Non-streaming FireRedVAD backend (``pip install fireredvad[cpu]``).

    The heavy ``fireredvad`` package and its ``cmvn.ark``/``model.pth.tar`` snapshot are
    loaded lazily, only when this provider is actually used, so importing the module and
    building the rest of the pipeline stay dependency-free. The threshold and duration
    knobs of :class:`~sa_core.config.models.VadConfig` are mapped onto ``FireRedVadConfig``
    frames (10 ms each); the shared ``vad.robustness`` leveler and the same lower-threshold
    retry ladder the Silero backend uses apply here too.
    """

    def __init__(self, config: VadConfig, *, device: str = "cpu"):
        self.config = config
        self.device = device
        self._use_gpu = device == "cuda" or (device == "auto" and cuda_is_available())
        # Keyed by speech threshold so the robustness retry ladder reuses a loaded
        # snapshot instead of reloading weights for each attempted threshold.
        self._models: dict[float, Any] = {}
        self._load_lock = threading.Lock()

    def _create_model(self, threshold: float) -> Any:
        try:
            from fireredvad import FireRedVad, FireRedVadConfig
        except ImportError as exc:
            raise ModelUnavailableError(
                "FireRedVAD is selected but unavailable. Install the 'firered' extra "
                "(pip install 'fireredvad[cpu]')."
            ) from exc
        model_dir = self.config.model_dir
        if not all((model_dir / name).is_file() for name in ("cmvn.ark", "model.pth.tar")):
            raise ModelUnavailableError(
                f"FireRedVAD snapshot not found under {model_dir}. "
                "Fetch it with 'python scripts/download_models.py fireredvad' or point "
                "vad.model_dir at a directory containing cmvn.ark and model.pth.tar."
            )
        vad_config = FireRedVadConfig(
            use_gpu=self._use_gpu,
            smooth_window_size=self.config.smooth_window_size,
            speech_threshold=threshold,
            min_speech_frame=max(1, round(self.config.min_speech_duration_ms / _FRAME_SHIFT_MS)),
            min_silence_frame=max(1, round(self.config.min_silence_duration_ms / _FRAME_SHIFT_MS)),
        )
        return FireRedVad.from_pretrained(str(model_dir), vad_config)

    def _model_for(self, threshold: float) -> Any:
        model = self._models.get(threshold)
        if model is not None:
            return model
        with self._load_lock:
            model = self._models.get(threshold)
            if model is None:
                model = self._create_model(threshold)
                self._models[threshold] = model
            return model

    def warm_up(self) -> None:
        self._model_for(self.config.threshold)

    @staticmethod
    def _to_int16(samples: np.ndarray) -> np.ndarray:
        # ``AudioFeat.extract`` feeds the samples straight into the Kaldi fbank, which is
        # calibrated against int16 PCM (what ``sf.read(dtype="int16")`` yields). The
        # pipeline's float32 [-1, 1] contract is rescaled to that range here.
        clipped = np.clip(samples, -1.0, 1.0)
        return np.ascontiguousarray((clipped * 32767.0).astype(np.int16))

    def _segments(self, audio: AudioStream, threshold: float) -> list[SpeechSegment]:
        model = self._model_for(threshold)
        result, _ = model.detect(self._to_int16(audio.samples))
        return [
            SpeechSegment(float(start), float(end)) for start, end in result.get("timestamps", [])
        ]

    def detect(self, audio: AudioStream) -> list[SpeechSegment]:
        return self.detect_with_diagnostics(audio).segments

    def detect_with_diagnostics(self, audio: AudioStream) -> VadDetectionResult:
        if audio.sample_rate != _REQUIRED_SAMPLE_RATE:
            raise ModelUnavailableError(
                f"FireRedVAD requires {_REQUIRED_SAMPLE_RATE} Hz audio but received "
                f"{audio.sample_rate} Hz; set audio.target_sample_rate to "
                f"{_REQUIRED_SAMPLE_RATE}."
            )
        robustness = self.config.robustness
        vad_audio, level = vad_levelled_copy(audio, robustness)
        thresholds = [self.config.threshold]
        segments = self._segments(vad_audio, self.config.threshold)
        retries_attempted = 0
        if not segments and robustness.enabled and not level.is_silent:
            for threshold in robustness.retry_thresholds:
                if threshold >= self.config.threshold:
                    continue
                retries_attempted += 1
                thresholds.append(threshold)
                candidate = self._segments(vad_audio, threshold)
                if candidate:
                    segments = candidate
                    break
        diagnostics = level.as_dict() | {
            "provider": "firered",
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
