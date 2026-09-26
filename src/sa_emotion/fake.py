import numpy as np

from .base import EMOTION_LABELS, EmotionAnalyzer


class DeterministicFakeEmotionAnalyzer(EmotionAnalyzer):
    @property
    def model_key(self) -> str:
        return "fake_emotion_deterministic"

    def predict(self, audio: np.ndarray, sample_rate: int) -> dict[str, float]:
        samples = np.asarray(audio, dtype=np.float32).reshape(-1)
        if not samples.size:
            raise ValueError("Cannot analyze empty audio")
        spectrum = np.abs(np.fft.rfft(samples, n=max(256, min(4096, samples.size))))
        centroid = float(
            np.sum(np.fft.rfftfreq(max(256, min(4096, samples.size)), 1 / sample_rate) * spectrum)
            / max(float(np.sum(spectrum)), 1e-8)
        )
        selected = min(len(EMOTION_LABELS) - 1, int(centroid // 250))
        scores = np.full(len(EMOTION_LABELS), 0.02, dtype=np.float64)
        scores[selected] = 0.84
        scores /= scores.sum()
        return dict(zip(EMOTION_LABELS, (float(value) for value in scores), strict=True))
