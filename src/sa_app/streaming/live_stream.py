import json
import tempfile
import wave
from copy import copy
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np

from sa_core.audio.preprocessor import AudioPreprocessor
from sa_core.exceptions import InvalidAudioError
from sa_core.types import AudioData

if TYPE_CHECKING:
    from sa_emotion import EmotionAnalysisService
    from sa_speaker.speaker_engine import SpeakerEngine


class TelephonyLiveStreamHandler:
    """Buffer and process PCM16LE telephony frames without changing channel ownership."""

    sample_rate = 8_000
    channels = 2
    sample_width_bytes = 2
    frame_bytes = channels * sample_width_bytes

    def __init__(self, max_duration_seconds: float):
        self.max_duration_seconds = max_duration_seconds
        self._pcm = bytearray()
        self._emotion_sequence = 0
        self._next_emotion_end_seconds: float | None = None
        self.generation = 0

    @property
    def duration_seconds(self) -> float:
        return len(self._pcm) / (self.sample_rate * self.frame_bytes)

    def append(self, chunk: bytes) -> dict[str, Any]:
        if not chunk:
            raise InvalidAudioError("Streaming audio chunk is empty")
        if len(chunk) % self.frame_bytes:
            raise InvalidAudioError(
                "PCM chunk must contain complete 16-bit stereo frames (4-byte alignment)"
            )
        next_size = len(self._pcm) + len(chunk)
        maximum = int(self.max_duration_seconds * self.sample_rate * self.frame_bytes)
        if next_size > maximum:
            raise InvalidAudioError(
                f"Stream exceeds configured limit of {self.max_duration_seconds:.3f}s"
            )
        self._pcm.extend(chunk)
        return {
            "type": "ack",
            "receivedBytes": len(chunk),
            "bufferedBytes": len(self._pcm),
            "durationSeconds": self.duration_seconds,
        }

    def reset(self) -> None:
        self._pcm.clear()
        self._emotion_sequence = 0
        self._next_emotion_end_seconds = None
        self.generation += 1

    def emotion_windows(
        self, window_seconds: float, hop_seconds: float
    ) -> list[tuple[int, float, float, bytes]]:
        if self._next_emotion_end_seconds is None:
            self._next_emotion_end_seconds = window_seconds
        output = []
        while self.duration_seconds + 1e-9 >= self._next_emotion_end_seconds:
            end = self._next_emotion_end_seconds
            start = max(0.0, end - window_seconds)
            start_byte = round(start * self.sample_rate) * self.frame_bytes
            end_byte = round(end * self.sample_rate) * self.frame_bytes
            self._emotion_sequence += 1
            output.append(
                (self._emotion_sequence, start, end, bytes(self._pcm[start_byte:end_byte]))
            )
            self._next_emotion_end_seconds += hop_seconds
        return output

    def _write_wav(self, pcm: bytes) -> Path:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".wav") as handle:
            path = Path(handle.name)
        with wave.open(str(path), "wb") as output:
            output.setnchannels(self.channels)
            output.setsampwidth(self.sample_width_bytes)
            output.setframerate(self.sample_rate)
            output.writeframes(pcm)
        return path

    def window_audio(self, pcm: bytes) -> AudioData:
        if not pcm:
            raise InvalidAudioError("Emotion window is empty")
        raw = np.frombuffer(pcm, dtype=np.int16).reshape(-1, self.channels).T
        samples = np.ascontiguousarray(
            np.clip(raw.astype(np.float32) / 32768.0, -1.0, 1.0),
            dtype=np.float32,
        )
        return AudioData(samples, self.sample_rate)

    def window_path(self, pcm: bytes) -> Path:
        if not pcm:
            raise InvalidAudioError("Emotion window is empty")
        return self._write_wav(pcm)

    def process(self, pipeline: "SpeakerEngine", metric: str | None = None):
        if not self._pcm:
            raise InvalidAudioError("No PCM audio has been received")
        path = self._write_wav(bytes(self._pcm))
        try:
            stream_pipeline = copy(pipeline)
            stream_audio_config = pipeline.config.audio.model_copy(
                update={"channel_mode": "split_channels", "prefer_channel_separation": True}
            )
            stream_pipeline.preprocessor = AudioPreprocessor(stream_audio_config)
            try:
                return stream_pipeline.process(path, metric)
            except TypeError as exc:
                if "positional argument" not in str(exc):
                    raise
                return stream_pipeline.process(path)
        finally:
            path.unlink(missing_ok=True)
            self.reset()

    def process_with_emotion(
        self,
        pipeline: "SpeakerEngine",
        emotion_service: "EmotionAnalysisService",
        metric: str | None = None,
    ):
        if not self._pcm:
            raise InvalidAudioError("No PCM audio has been received")
        path = self._write_wav(bytes(self._pcm))
        try:
            stream_pipeline = copy(pipeline)
            stream_audio_config = pipeline.config.audio.model_copy(
                update={"channel_mode": "split_channels", "prefer_channel_separation": True}
            )
            stream_pipeline.preprocessor = AudioPreprocessor(stream_audio_config)
            try:
                processing = stream_pipeline.process(path, metric)
            except TypeError as exc:
                if "positional argument" not in str(exc):
                    raise
                processing = stream_pipeline.process(path)
            emotion = emotion_service.analyze_audio(path, channel_mode="split_channels")
            return processing, emotion
        finally:
            path.unlink(missing_ok=True)
            self.reset()


def parse_stream_command(payload: str) -> str:
    try:
        value = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise InvalidAudioError("Stream control message must be valid JSON") from exc
    command = value.get("type") if isinstance(value, dict) else None
    if command not in {"process", "reset", "close"}:
        raise InvalidAudioError("Stream control type must be process, reset, or close")
    return command
