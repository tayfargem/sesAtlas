from dataclasses import asdict, dataclass, replace

import numpy as np

from sa_core.config.models import VadRobustnessConfig
from sa_core.types import AudioStream

_EPSILON = 1e-12


def _dbfs(value: float) -> float:
    return float(20.0 * np.log10(max(value, _EPSILON)))


@dataclass(frozen=True, slots=True)
class AudioLevelDiagnostics:
    peak: float
    peak_dbfs: float
    rms: float
    rms_dbfs: float
    frame_rms_dbfs: float
    clipping_ratio: float
    is_silent: bool
    applied_gain_db: float = 0.0

    def as_dict(self) -> dict[str, float | bool]:
        return asdict(self)


def analyze_audio_level(audio: AudioStream, config: VadRobustnessConfig) -> AudioLevelDiagnostics:
    samples = np.asarray(audio.samples, dtype=np.float32)
    peak = float(np.max(np.abs(samples))) if samples.size else 0.0
    rms = float(np.sqrt(np.mean(np.square(samples, dtype=np.float64)))) if samples.size else 0.0
    frame_size = max(1, round(audio.sample_rate * config.frame_duration_ms / 1_000))
    frame_rms = [
        float(np.sqrt(np.mean(np.square(samples[index : index + frame_size], dtype=np.float64))))
        for index in range(0, samples.size, frame_size)
        if samples[index : index + frame_size].size
    ]
    frame_rms_dbfs = (
        _dbfs(float(np.percentile(frame_rms, config.frame_percentile))) if frame_rms else _dbfs(0.0)
    )
    return AudioLevelDiagnostics(
        peak=peak,
        peak_dbfs=_dbfs(peak),
        rms=rms,
        rms_dbfs=_dbfs(rms),
        frame_rms_dbfs=frame_rms_dbfs,
        clipping_ratio=float(np.mean(np.abs(samples) >= 0.999)) if samples.size else 0.0,
        is_silent=frame_rms_dbfs < config.silence_threshold_dbfs,
    )


def vad_levelled_copy(
    audio: AudioStream, config: VadRobustnessConfig
) -> tuple[AudioStream, AudioLevelDiagnostics]:
    diagnostics = analyze_audio_level(audio, config)
    if (
        not config.enabled
        or diagnostics.is_silent
        or diagnostics.frame_rms_dbfs >= config.target_frame_rms_dbfs
    ):
        return audio, diagnostics
    requested_gain_db = min(
        config.max_gain_db,
        config.target_frame_rms_dbfs - diagnostics.frame_rms_dbfs,
    )
    ceiling = 10.0 ** (config.peak_ceiling_dbfs / 20.0)
    # The leveller only runs on signals that need boosting, so the gain never
    # drops below 1: a loud transient in otherwise quiet speech is limited by
    # the clip below, not by attenuating the whole signal.
    gain = max(
        1.0,
        min(10.0 ** (requested_gain_db / 20.0), ceiling / max(diagnostics.peak, _EPSILON)),
    )
    gain_db = _dbfs(gain)
    samples = np.ascontiguousarray(
        np.clip(audio.samples * gain, -ceiling, ceiling), dtype=np.float32
    )
    adjusted = replace(diagnostics, applied_gain_db=gain_db)
    return AudioStream(audio.label, samples, audio.sample_rate, audio.source_channel), adjusted
