from math import gcd
from pathlib import Path
from typing import Literal

import numpy as np
from scipy.signal import resample_poly

from sa_core.config.models import AudioConfig
from sa_core.exceptions import AudioSkippedError, InvalidAudioError
from sa_core.types import AudioData, AudioStream

# ``enrollment`` applies the pre-flight registration limits (skip rules, over-duration
# policy, analysis-window crop). ``inference`` — single-input processing, emotion and
# benchmark — never discards or rejects input; only resampling/normalization applies.
ProcessingScope = Literal["enrollment", "inference"]


class AudioPreprocessor:
    def __init__(self, config: AudioConfig):
        self.config = config

    def preprocess(self, audio: AudioData, *, scope: ProcessingScope = "enrollment") -> AudioData:
        if scope == "enrollment":
            self._raise_if_skipped(audio)
            samples = audio.samples
            origin_seconds = 0.0
            if self._active_window():
                # An explicit head/tail window is an explicit crop request and
                # takes precedence over the generic max-duration policy: "keep
                # the last N seconds" must read the true end of a long recording
                # instead of rejecting it (or truncating from the start first).
                # A tail window crops the head, so the stream no longer starts
                # at the file's zero; the offset is carried on the result so
                # derived timings can be mapped back to file positions.
                samples, origin_seconds = self._apply_analysis_window(samples, audio.sample_rate)
            else:
                max_samples = int(audio.sample_rate * self.config.max_duration_seconds)
                if samples.shape[1] > max_samples:
                    if self.config.over_duration_policy == "reject":
                        raise InvalidAudioError(
                            f"Audio duration {audio.duration_seconds:.3f}s exceeds "
                            f"the configured limit {self.config.max_duration_seconds:.3f}s"
                        )
                    samples = samples[:, :max_samples]
        else:
            samples = audio.samples
            origin_seconds = audio.origin_seconds
        if audio.sample_rate != self.config.target_sample_rate:
            common = gcd(audio.sample_rate, self.config.target_sample_rate)
            up = self.config.target_sample_rate // common
            down = audio.sample_rate // common
            samples = resample_poly(samples, up, down, axis=1).astype(np.float32)
        return AudioData(
            np.ascontiguousarray(np.clip(samples, -1.0, 1.0), dtype=np.float32),
            self.config.target_sample_rate,
            audio.source,
            origin_seconds=origin_seconds,
        )

    def streams(self, audio: AudioData) -> list[AudioStream]:
        mode = self.config.channel_mode
        split = mode == "split_channels" or (
            mode == "auto" and audio.channels == 2 and self.config.prefer_channel_separation
        )
        if split and mode == "auto":
            # Strongly correlated channels are normally a stereo microphone/crosstalk copy,
            # not two independent speakers. Explicit split_channels remains an override.
            left = audio.samples[0]
            right = audio.samples[1]
            left_energy = float(np.mean(left * left))
            right_energy = float(np.mean(right * right))
            if min(left_energy, right_energy) < 1e-8:
                split = False
            else:
                correlation = float(np.corrcoef(left, right)[0, 1])
                split = not np.isfinite(correlation) or correlation < 0.95
        if split:
            return [
                AudioStream(
                    f"CHANNEL_{channel}",
                    audio.samples[channel],
                    audio.sample_rate,
                    channel,
                    origin_seconds=audio.origin_seconds,
                )
                for channel in range(audio.channels)
            ]
        return [self.merged_stream(audio)]

    def merged_stream(self, audio: AudioData) -> AudioStream:
        """Return the configured mono mix of every channel.

        Analysis uses this when channels stay merged; enrolment reuses it when
        a multi-stream file arrives without an explicit channel selection, so
        both stages hear the same mixture instead of enrolment silently
        falling back to a plain mean.
        """
        mono: np.ndarray
        if self.config.mono_merge == "energy_select" and audio.channels > 1:
            mono = self._energy_select_merge(audio.samples, audio.sample_rate)
        else:
            mono = np.ascontiguousarray(np.mean(audio.samples, axis=0, dtype=np.float32))
        return AudioStream(
            "SPEAKER_00",
            np.ascontiguousarray(mono),
            audio.sample_rate,
            origin_seconds=audio.origin_seconds,
        )

    def _energy_select_merge(self, samples: np.ndarray, sample_rate: int) -> np.ndarray:
        channels = samples.shape[0]
        total = samples.shape[1]
        if channels <= 1:
            return np.ascontiguousarray(samples[0], dtype=np.float32)
        step = max(1, int(sample_rate * self.config.merge_window_seconds))
        padded = ((total + step - 1) // step) * step
        buffer = np.zeros((channels, padded), dtype=np.float32)
        buffer[:, :total] = samples
        frames = buffer.reshape(channels, -1, step)
        energy = np.mean(frames * frames, axis=2)
        best = np.argmax(energy, axis=0)
        selected = frames[best, np.arange(len(best)), :].reshape(-1)[:total]
        return np.ascontiguousarray(selected, dtype=np.float32)

    def _apply_analysis_window(
        self, samples: np.ndarray, sample_rate: int
    ) -> tuple[np.ndarray, float]:
        """Crop to the configured window, reporting where the result starts.

        Returns the samples and their offset in seconds inside the input: a
        tail window keeps the last ``seconds`` and therefore crops the head,
        so every position inside the result is offset by the dropped amount;
        head/full windows and windows that fit keep the zero position.
        """
        origin = self.config.analysis_window_origin
        seconds = self.config.analysis_window_seconds
        if origin == "full" or seconds is None or seconds <= 0:
            return samples, 0.0
        limit = int(sample_rate * seconds)
        if samples.shape[1] <= limit:
            return samples, 0.0
        if origin == "tail":
            return samples[:, -limit:], (samples.shape[1] - limit) / sample_rate
        return samples[:, :limit], 0.0

    def _active_window(self) -> bool:
        return (
            self.config.analysis_window_origin != "full"
            and self.config.analysis_window_seconds is not None
            and self.config.analysis_window_seconds > 0
        )

    def _raise_if_skipped(self, audio: AudioData) -> None:
        if (
            self.config.min_file_duration_seconds > 0
            and audio.duration_seconds < self.config.min_file_duration_seconds
        ):
            self._skip(
                "TOO_SHORT",
                f"Audio duration {audio.duration_seconds:.3f}s is below the "
                f"minimum {self.config.min_file_duration_seconds:.3f}s",
            )
        if self.config.min_file_size_bytes > 0 and audio.source is not None:
            self._raise_if_small_file(audio.source)

    def _raise_if_small_file(self, source: Path) -> None:
        try:
            path = Path(source)
            if path.is_file() and path.stat().st_size < self.config.min_file_size_bytes:
                self._skip(
                    "SMALL_FILE",
                    f"Audio file is below the minimum size {self.config.min_file_size_bytes} bytes",
                )
        except OSError:
            pass

    def _skip(self, code: str, message: str) -> None:
        if self.config.skip_policy == "error":
            raise InvalidAudioError(message)
        raise AudioSkippedError(message, code=code)
