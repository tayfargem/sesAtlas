from abc import ABC, abstractmethod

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
    @property
    @abstractmethod
    def model_key(self) -> str:
        pass

    @abstractmethod
    def predict(self, audio: np.ndarray, sample_rate: int) -> dict[str, float]:
        pass
