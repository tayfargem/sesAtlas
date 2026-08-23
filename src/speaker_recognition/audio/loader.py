from pathlib import Path

import numpy as np
import soundfile as sf

from speaker_recognition.domain.models import AudioData
from speaker_recognition.exceptions import InvalidAudioError


def load_audio(path: str | Path) -> AudioData:
    source = Path(path)
    try:
        samples, sample_rate = sf.read(source, dtype="float32", always_2d=True)
    except (RuntimeError, OSError, ValueError) as exc:
        raise InvalidAudioError(f"Unable to read audio file '{source}': {exc}") from exc
    if samples.size == 0 or sample_rate <= 0:
        raise InvalidAudioError(f"Audio file '{source}' is empty")
    if not np.isfinite(samples).all():
        raise InvalidAudioError(f"Audio file '{source}' contains non-finite samples")
    samples = np.clip(samples.T, -1.0, 1.0).astype(np.float32, copy=False)
    return AudioData(np.ascontiguousarray(samples), int(sample_rate), source)
