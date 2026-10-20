import queue
from typing import Any

import numpy as np

from sa_core.audio import vad_levelled_copy
from sa_core.config.models import VadConfig
from sa_core.exceptions import ModelUnavailableError
from sa_core.types import AudioStream, SpeechSegment, VadDetectionResult

from .base import VoiceActivityDetector

#: TEN VAD ships a fixed 16 kHz pipeline: a 256-sample hop is one 16 ms frame.
_REQUIRED_SAMPLE_RATE = 16_000
_FRAME_HOP = 256
_FRAME_SECONDS = _FRAME_HOP / _REQUIRED_SAMPLE_RATE  # 0.016 s


class TenVadVoiceActivityDetector(VoiceActivityDetector):
    """Non-streaming TEN VAD backend (``pip install ten-vad``).

    The ``ten-vad`` wheel bundles the small ``ten-vad.onnx`` model and its native
    runtime, so — unlike FireRedVAD — there is no separate snapshot to download. The
    heavy package is imported lazily, only when this provider is actually used. Each
    frame call returns a raw speech probability; the backend thresholds that itself, so
    the shared ``vad.robustness`` lower-threshold retry ladder needs only one handler.
    """

    def __init__(self, config: VadConfig, *, device: str = "cpu"):
        self.config = config
        self.device = device
        # One native handler owns mutable per-call outputs, so it is not thread-safe;
        # hand them out one at a time like the Silero backend's pool.
        self._pool: queue.LifoQueue[Any] = queue.LifoQueue()

    def _create_model(self) -> Any:
        try:
            from ten_vad import TenVad
        except ImportError as exc:
            raise ModelUnavailableError(
                "TEN VAD is selected but unavailable. Install the 'ten' extra "
                "(pip install 'ten-vad')."
            ) from exc
        try:
            # The threshold is baked into the native handler's flag output, but we
            # threshold the returned probability ourselves, so the 0.5 here is only
            # a placeholder that every retry level ignores.
            return TenVad(hop_size=_FRAME_HOP, threshold=0.5)
        except Exception as exc:
            raise ModelUnavailableError(
                "TEN VAD could not start. The 'ten-vad' package bundles a native "
                "library that needs the system libc++ runtime; on Linux install the "
                "'libc++' package for your distribution."
            ) from exc

    def warm_up(self) -> None:
        if self._pool.empty():
            self._pool.put(self._create_model())

    def _acquire_model(self) -> Any:
        if self._pool.empty():
            return self._create_model()
        return self._pool.get_nowait()

    def _release_model(self, vad: Any) -> None:
        self._pool.put(vad)

    @staticmethod
    def _to_int16(samples: np.ndarray) -> np.ndarray:
        # The native runtime expects int16 PCM, matching what the pipeline's float32
        # [-1, 1] contract rescales to.
        clipped = np.clip(samples, -1.0, 1.0)
        return np.ascontiguousarray((clipped * 32767.0).astype(np.int16))

    def _frame_flags(self, vad: Any, pcm: np.ndarray, threshold: float) -> np.ndarray:
        hop = _FRAME_HOP
        n_frames = len(pcm) // hop
        flags = np.empty(n_frames, dtype=bool)
        for index in range(n_frames):
            frame = pcm[index * hop : (index + 1) * hop]
            probability, _ = vad.process(frame)
            flags[index] = probability >= threshold
        return flags

    def _flags_to_segments(self, flags: np.ndarray) -> list[SpeechSegment]:
        min_speech = self.config.min_speech_duration_ms / 1000.0
        min_silence = self.config.min_silence_duration_ms / 1000.0
        segments: list[SpeechSegment] = []
        start: int | None = None
        last_true = -1
        for index, active in enumerate(flags):
            if active:
                if start is None:
                    start = index
                last_true = index
            elif start is not None and (index - last_true - 1) * _FRAME_SECONDS >= min_silence:
                end = last_true + 1
                if (end - start) * _FRAME_SECONDS >= min_speech:
                    segments.append(SpeechSegment(start * _FRAME_SECONDS, end * _FRAME_SECONDS))
                start = None
        if start is not None:
            end = last_true + 1
            if (end - start) * _FRAME_SECONDS >= min_speech:
                segments.append(SpeechSegment(start * _FRAME_SECONDS, end * _FRAME_SECONDS))
        return segments

    def _segments(self, audio: AudioStream, threshold: float) -> list[SpeechSegment]:
        vad = self._acquire_model()
        try:
            flags = self._frame_flags(vad, self._to_int16(audio.samples), threshold)
        finally:
            self._release_model(vad)
        return self._flags_to_segments(flags)

    def detect(self, audio: AudioStream) -> list[SpeechSegment]:
        return self.detect_with_diagnostics(audio).segments

    def detect_with_diagnostics(self, audio: AudioStream) -> VadDetectionResult:
        if audio.sample_rate != _REQUIRED_SAMPLE_RATE:
            raise ModelUnavailableError(
                f"TEN VAD requires {_REQUIRED_SAMPLE_RATE} Hz audio but received "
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
            "provider": "ten",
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
