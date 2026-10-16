from abc import ABC, abstractmethod
from collections.abc import Sequence

import numpy as np

EMOTION_LABELS = (
    "angry",
    "disgusted",
    "fearful",
    "happy",
    "neutral",
    "other",
    "sad",
    "surprised",
    "unknown",
)


class EmotionAnalyzer(ABC):
    def warm_up(self) -> None:
        """Prepare optional runtime resources before the first request."""
        return None

    @property
    @abstractmethod
    def model_key(self) -> str:
        pass

    @abstractmethod
    def predict(self, audio: np.ndarray, sample_rate: int) -> dict[str, float]:
        pass

    def predict_batch(
        self, audio_list: Sequence[np.ndarray], sample_rate: int
    ) -> list[dict[str, float]]:
        return [self.predict(audio, sample_rate) for audio in audio_list]
