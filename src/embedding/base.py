from abc import ABC, abstractmethod
from collections.abc import Sequence

import numpy as np


class SpeakerEmbedder(ABC):
    @abstractmethod
    def embed(self, audio: np.ndarray, sample_rate: int) -> np.ndarray:
        """Return one speaker embedding for one mono waveform."""

    def embed_batch(self, audio: Sequence[np.ndarray], sample_rate: int) -> np.ndarray:
        return np.stack([self.embed(item, sample_rate) for item in audio])

    @property
    @abstractmethod
    def dimension(self) -> int:
        pass

    @property
    @abstractmethod
    def model_key(self) -> str:
        pass
