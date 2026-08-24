from collections.abc import Sequence
from threading import RLock

import numpy as np

from speaker_recognition.config.models import SearchConfig
from speaker_recognition.domain.models import QueryEmbeddingSet, SpeakerProfile, SpeakerReference
from speaker_recognition.exceptions import EmbeddingDimensionMismatchError
from speaker_recognition.matching import metric_scores

from .base import CandidateSearchBackend


def _top_indices(scores: np.ndarray, count: int) -> np.ndarray:
    if scores.size <= count:
        return np.argsort(-scores, kind="stable")
    selected = np.argpartition(scores, -count)[-count:]
    return selected[np.argsort(-scores[selected], kind="stable")]


class NumPySearchBackend(CandidateSearchBackend):
    def __init__(self, model_key: str, dimension: int, config: SearchConfig | None = None):
        super().__init__(model_key, dimension, config)
        self._reference_matrix: np.ndarray = np.empty((0, dimension), dtype=np.float32)
        self._reference_ids: np.ndarray = np.empty(0, dtype=np.int64)
        self._profile_matrix: np.ndarray = np.empty((0, dimension), dtype=np.float32)
        self._profile_speakers: list[str] = []
        self._lock = RLock()
        self.revision = 0

    @staticmethod
    def _weighted_mean(scores: np.ndarray, weights: np.ndarray) -> np.ndarray:
        w = weights[:, None] if weights.ndim == 1 else weights
        w_sum = float(w.sum())
        if w_sum <= 0:
            w = np.ones((scores.shape[0], 1), dtype=np.float32)
            w_sum = float(w.sum())
        return (scores * w).sum(axis=0) / w_sum

    def _candidate_speakers(self, query: QueryEmbeddingSet, metric: str) -> list[str]:
        with self._lock:
            if not self._profiles_by_speaker:
                return []
            best: dict[str, float] = {}
            if metric == "hybrid":
                if self._reference_matrix.size:
                    cosine_mat, _ = metric_scores(
                        query.windows, self._reference_matrix, "cosine", self.config
                    )
                    hamming_mat, _ = metric_scores(
                        query.windows, self._reference_matrix, "hamming", self.config
                    )
                    cosine_mean = self._weighted_mean(cosine_mat, query.weights)
                    hamming_mean = self._weighted_mean(hamming_mat, query.weights)
                    hybrid_mean = (
                        self.config.hybrid.cosine_weight * ((cosine_mean + 1.0) / 2.0)
                        + self.config.hybrid.hamming_weight * hamming_mean
                    )
                    for index in _top_indices(hybrid_mean, self.config.reference_top_k):
                        reference = self._references_by_id[int(self._reference_ids[index])]
                        best[reference.speaker_id] = max(
                            best.get(reference.speaker_id, -float("inf")),
                            float(hybrid_mean[index]),
                        )
                if self._profile_matrix.size:
                    cosine_mat, _ = metric_scores(
                        query.centroid.reshape(1, -1),
                        self._profile_matrix,
                        "cosine",
                        self.config,
                    )
                    hamming_mat, _ = metric_scores(
                        query.centroid.reshape(1, -1),
                        self._profile_matrix,
                        "hamming",
                        self.config,
                    )
                    hybrid_val = (
                        self.config.hybrid.cosine_weight * ((cosine_mat[0] + 1.0) / 2.0)
                        + self.config.hybrid.hamming_weight * hamming_mat[0]
                    )
                    for index in _top_indices(hybrid_val, self.config.centroid_top_k):
                        speaker_id = self._profile_speakers[int(index)]
                        best[speaker_id] = max(
                            best.get(speaker_id, -float("inf")),
                            float(hybrid_val[index]),
                        )
            else:
                if self._reference_matrix.size:
                    reference_scores, _ = metric_scores(
                        query.windows, self._reference_matrix, metric, self.config
                    )
                    mean_scores = self._weighted_mean(reference_scores, query.weights)
                    for index in _top_indices(mean_scores, self.config.reference_top_k):
                        reference = self._references_by_id[int(self._reference_ids[index])]
                        best[reference.speaker_id] = max(
                            best.get(reference.speaker_id, -float("inf")),
                            float(mean_scores[index]),
                        )
                if self._profile_matrix.size:
                    centroid_scores, _ = metric_scores(
                        query.centroid.reshape(1, -1),
                        self._profile_matrix,
                        metric,
                        self.config,
                    )
                    values = centroid_scores[0]
                    for index in _top_indices(values, self.config.centroid_top_k):
                        speaker_id = self._profile_speakers[int(index)]
                        best[speaker_id] = max(
                            best.get(speaker_id, -float("inf")),
                            float(values[index]),
                        )
            return [
                speaker_id
                for speaker_id, _ in sorted(best.items(), key=lambda item: (-item[1], item[0]))[
                    : self.config.max_candidate_speakers
                ]
            ]

    def rebuild(
        self,
        profiles: Sequence[SpeakerProfile],
        revision: int = 0,
        references: Sequence[SpeakerReference] | None = None,
    ) -> None:
        selected_profiles = list(profiles)
        for profile in selected_profiles:
            if profile.model_key != self.model_key or profile.dimension != self.dimension:
                raise EmbeddingDimensionMismatchError(
                    "Profile is incompatible with the NumPy index"
                )
        selected_references = (
            list(references)
            if references is not None
            else self._synthetic_references(selected_profiles)
        )
        for reference in selected_references:
            if reference.model_key != self.model_key or reference.dimension != self.dimension:
                raise EmbeddingDimensionMismatchError(
                    "Reference is incompatible with the NumPy index"
                )
        with self._lock:
            selected_references = self._set_catalog(selected_profiles, selected_references)
            self._reference_matrix = (
                np.ascontiguousarray(
                    np.stack([item.embedding for item in selected_references]), dtype=np.float32
                )
                if selected_references
                else np.empty((0, self.dimension), dtype=np.float32)
            )
            self._reference_ids = np.asarray(
                [item.internal_id for item in selected_references], dtype=np.int64
            )
            self._profile_matrix = (
                np.ascontiguousarray(
                    np.stack([item.embedding for item in selected_profiles]), dtype=np.float32
                )
                if selected_profiles
                else np.empty((0, self.dimension), dtype=np.float32)
            )
            self._profile_speakers = [item.speaker_id for item in selected_profiles]
            self.revision = revision

    def add_or_update(self, profile: SpeakerProfile) -> None:
        profiles = [
            item
            for item in self._profiles_by_speaker.values()
            if item.internal_id != profile.internal_id
        ]
        profiles.append(profile)
        profiles.sort(key=lambda item: item.internal_id)
        references = [
            item
            for item in self._references_by_id.values()
            if item.speaker_internal_id != profile.internal_id
        ]
        references.extend(self._synthetic_references([profile]))
        self.rebuild(profiles, self.revision, references)

    def remove(self, internal_id: int) -> None:
        profiles = [
            item for item in self._profiles_by_speaker.values() if item.internal_id != internal_id
        ]
        references = [
            item
            for item in self._references_by_id.values()
            if item.speaker_internal_id != internal_id
        ]
        self.rebuild(profiles, self.revision, references)
