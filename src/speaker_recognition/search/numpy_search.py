from collections.abc import Sequence
from threading import RLock

import numpy as np

from speaker_recognition.config.models import SearchConfig
from speaker_recognition.domain.models import QueryEmbeddingSet, SpeakerProfile, SpeakerReference
from speaker_recognition.exceptions import EmbeddingDimensionMismatchError
from speaker_recognition.matching import (
    hybrid_retrieval_score,
    merge_candidate_terms,
    metric_scores,
)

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
        self._sub_center_matrix: np.ndarray = np.empty((0, dimension), dtype=np.float32)
        self._sub_center_speakers: list[str] = []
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
            metrics = ("cosine", "hamming") if metric == "hybrid" else (metric,)
            # Per-reference weighted window mean for every retrieval metric.
            reference_means: dict[str, dict[int, float]] = {m: {} for m in metrics}
            if self._reference_matrix.size:
                for retrieval_metric in metrics:
                    scores, _ = metric_scores(
                        query.windows, self._reference_matrix, retrieval_metric, self.config
                    )
                    means = self._weighted_mean(scores, query.weights)
                    for column, identifier in enumerate(self._reference_ids):
                        reference_means[retrieval_metric][int(identifier)] = float(means[column])
            centroid_means: dict[str, dict[str, float]] = {m: {} for m in metrics}
            if self._profile_matrix.size:
                for retrieval_metric in metrics:
                    scores, _ = metric_scores(
                        query.centroid.reshape(1, -1),
                        self._profile_matrix,
                        retrieval_metric,
                        self.config,
                    )
                    for column, speaker_id in enumerate(self._profile_speakers):
                        centroid_means[retrieval_metric][speaker_id] = float(scores[0, column])
            sub_centroid_means: dict[str, dict[str, float]] = {m: {} for m in metrics}
            if self._sub_center_matrix.size:
                for retrieval_metric in metrics:
                    scores, _ = metric_scores(
                        query.centroid.reshape(1, -1),
                        self._sub_center_matrix,
                        retrieval_metric,
                        self.config,
                    )
                    for column, speaker_id in enumerate(self._sub_center_speakers):
                        if (
                            speaker_id not in sub_centroid_means[retrieval_metric]
                            or float(scores[0, column])
                            > sub_centroid_means[retrieval_metric][speaker_id]
                        ):
                            sub_centroid_means[retrieval_metric][speaker_id] = float(
                                scores[0, column]
                            )

            def reference_term(speaker_id: str) -> float | None:
                values: list[float] = []
                for reference in self._references_by_speaker.get(speaker_id, []):
                    means = {
                        name: table.get(reference.internal_id)
                        for name, table in reference_means.items()
                    }
                    if metric == "hybrid":
                        value: float | None = hybrid_retrieval_score(
                            means.get("cosine"),
                            means.get("hamming"),
                            self.config.hybrid.cosine_weight,
                            self.config.hybrid.hamming_weight,
                        )
                    else:
                        value = means.get(metric)
                    if value is not None:
                        values.append(value)
                return max(values) if values else None

            def centroid_term(speaker_id: str) -> float | None:
                means: dict[str, float | None] = {}
                for name in metrics:
                    values: list[float] = []
                    primary = centroid_means[name].get(speaker_id)
                    if primary is not None:
                        values.append(primary)
                    best_sub = sub_centroid_means[name].get(speaker_id)
                    if best_sub is not None:
                        values.append(best_sub)
                    means[name] = max(values) if values else None
                if metric == "hybrid":
                    return hybrid_retrieval_score(
                        means.get("cosine"),
                        means.get("hamming"),
                        self.config.hybrid.cosine_weight,
                        self.config.hybrid.hamming_weight,
                    )
                return means.get(metric)

            speakers = set(self._profile_speakers) | set(self._references_by_speaker)
            scored: dict[str, float] = {}
            for speaker_id in speakers:
                merged = merge_candidate_terms(
                    reference_term(speaker_id),
                    centroid_term(speaker_id),
                    self.config.reference_evidence_weight,
                    self.config.centroid_evidence_weight,
                )
                if merged is not None:
                    scored[speaker_id] = merged
            return [
                speaker_id
                for speaker_id, _ in sorted(scored.items(), key=lambda item: (-item[1], item[0]))[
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
            for vector in profile.sub_centers:
                if np.asarray(vector, dtype=np.float32).size != self.dimension:
                    raise EmbeddingDimensionMismatchError(
                        "Sub-center is incompatible with the NumPy index"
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
            selected_references = self.set_catalog(selected_profiles, selected_references)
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
            sub_vectors = [
                vector for profile in selected_profiles for vector in profile.sub_centers
            ]
            self._sub_center_matrix = (
                np.ascontiguousarray(np.stack(sub_vectors), dtype=np.float32)
                if sub_vectors
                else np.empty((0, self.dimension), dtype=np.float32)
            )
            self._sub_center_speakers = [
                profile.speaker_id for profile in selected_profiles for _ in profile.sub_centers
            ]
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
