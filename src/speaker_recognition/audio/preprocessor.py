from math import gcd

import numpy as np
from scipy.signal import resample_poly

from speaker_recognition.config.models import AudioConfig
from speaker_recognition.domain.models import AudioData, AudioStream
from speaker_recognition.exceptions import InvalidAudioError


class AudioPreprocessor:
    def __init__(self, config: AudioConfig):
        self.config = config

    def preprocess(self, audio: AudioData) -> AudioData:
        max_samples = int(audio.sample_rate * self.config.max_duration_seconds)
        samples = audio.samples
        if samples.shape[1] > max_samples:
            if self.config.over_duration_policy == "reject":
                raise InvalidAudioError(
                    f"Audio duration {audio.duration_seconds:.3f}s exceeds "
                    f"the configured limit {self.config.max_duration_seconds:.3f}s"
                )
            samples = samples[:, :max_samples]
        if audio.sample_rate != self.config.target_sample_rate:
            common = gcd(audio.sample_rate, self.config.target_sample_rate)
            up = self.config.target_sample_rate // common
            down = audio.sample_rate // common
            samples = resample_poly(samples, up, down, axis=1).astype(np.float32)
        return AudioData(
            np.ascontiguousarray(np.clip(samples, -1.0, 1.0), dtype=np.float32),
            self.config.target_sample_rate,
            audio.source,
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
                split = not np.isfinite(correlation) or abs(correlation) < 0.95
        if split:
            return [
                AudioStream(
                    f"CHANNEL_{channel}", audio.samples[channel], audio.sample_rate, channel
                )
                for channel in range(audio.channels)
            ]
        mono = np.mean(audio.samples, axis=0, dtype=np.float32)
        return [AudioStream("SPEAKER_00", np.ascontiguousarray(mono), audio.sample_rate)]
