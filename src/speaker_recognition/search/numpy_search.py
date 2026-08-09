from collections.abc import Sequence
from threading import RLock

import numpy as np

from speaker_recognition.domain.models import SpeakerCandidate, SpeakerProfile
from speaker_recognition.exceptions import EmbeddingDimensionMismatchError
from speaker_recognition.utils.normalization import normalize_l2, normalize_l2_batch

from .base import SpeakerSearchBackend


class NumPySearchBackend(SpeakerSearchBackend):
    def __init__(self, model_key: str, dimension: int):
        self.model_key = model_key
        self.dimension = dimension
        self._matrix = np.empty((0, dimension), dtype=np.float32)
        self._profiles: list[SpeakerProfile] = []
        self._lock = RLock()

    def search(self, query: np.ndarray, top_k: int) -> list[SpeakerCandidate]:
        value = normalize_l2(query)
        if value.size != self.dimension:
            raise EmbeddingDimensionMismatchError(
                f"Query dimension {value.size} does not match index dimension {self.dimension}"
            )
        with self._lock:
            if not self._profiles:
                return []
            scores = self._matrix @ value
            order = np.argsort(-scores, kind="stable")[: min(top_k, scores.size)]
            return [
                SpeakerCandidate(
                    self._profiles[index].speaker_id,
                    float(scores[index]),
                    self._profiles[index].internal_id,
                )
                for index in order
            ]

    def rebuild(self, profiles: Sequence[SpeakerProfile], revision: int = 0) -> None:
        selected = list(profiles)
        for profile in selected:
            if profile.model_key != self.model_key or profile.dimension != self.dimension:
                raise EmbeddingDimensionMismatchError(
                    "Profile is incompatible with the NumPy index"
                )
        with self._lock:
            self._profiles = selected
            self._matrix = (
                normalize_l2_batch(np.stack([item.embedding for item in selected]))
                if selected
                else np.empty((0, self.dimension), dtype=np.float32)
            )

    def add_or_update(self, profile: SpeakerProfile) -> None:
        profiles = [item for item in self._profiles if item.internal_id != profile.internal_id]
        profiles.append(profile)
        profiles.sort(key=lambda item: item.internal_id)
        self.rebuild(profiles)

    def remove(self, internal_id: int) -> None:
        self.rebuild([item for item in self._profiles if item.internal_id != internal_id])
