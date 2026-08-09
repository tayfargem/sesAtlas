from abc import ABC, abstractmethod
from collections.abc import Sequence

import numpy as np

from speaker_recognition.domain.models import SpeakerCandidate, SpeakerProfile


class SpeakerSearchBackend(ABC):
    @abstractmethod
    def search(self, query: np.ndarray, top_k: int) -> list[SpeakerCandidate]:
        pass

    @abstractmethod
    def add_or_update(self, profile: SpeakerProfile) -> None:
        pass

    @abstractmethod
    def remove(self, internal_id: int) -> None:
        pass

    @abstractmethod
    def rebuild(self, profiles: Sequence[SpeakerProfile], revision: int = 0) -> None:
        pass

    def save(self) -> None:
        return None

    def load(self) -> None:
        return None
