import numpy as np

from sa_core.utils.normalization import normalize_l2

from .base import SpeakerEmbedder


class DeterministicFakeEmbedder(SpeakerEmbedder):
    """Small deterministic feature extractor used only by tests and demo config."""

    def __init__(self, dimension: int = 16, model_key: str = "fake_deterministic"):
        self._dimension = dimension
        self._model_key = model_key

    @property
    def dimension(self) -> int:
        return self._dimension

    @property
    def model_key(self) -> str:
        return self._model_key

    def embed(self, audio: np.ndarray, sample_rate: int) -> np.ndarray:
        samples = np.asarray(audio, dtype=np.float32).reshape(-1)
        if samples.size == 0:
            raise ValueError("Cannot embed empty audio")
        spectrum = np.abs(np.fft.rfft(samples, n=max(64, min(4096, samples.size))))
        bands = np.array_split(spectrum, self._dimension - 4)
        features = [float(np.mean(band)) if band.size else 0.0 for band in bands]
        features.extend(
            [
                float(np.mean(samples)),
                float(np.std(samples)),
                float(np.max(samples)),
                float(np.min(samples)),
            ]
        )
        return normalize_l2(np.asarray(features, dtype=np.float32))
