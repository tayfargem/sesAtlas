from abc import ABC, abstractmethod
from collections.abc import Sequence

import numpy as np

from speaker_recognition.config.models import SearchConfig
from speaker_recognition.domain.models import (
    QueryEmbeddingSet,
    SpeakerCandidate,
    SpeakerProfile,
    SpeakerReference,
)
from speaker_recognition.matching import query_from_vector, score_speaker


class SpeakerSearchBackend(ABC):
    config: SearchConfig

    @abstractmethod
    def search(
        self, query: np.ndarray | QueryEmbeddingSet, top_k: int, metric: str | None = None
    ) -> list[SpeakerCandidate]:
        pass

    @abstractmethod
    def add_or_update(self, profile: SpeakerProfile) -> None:
        pass

    @abstractmethod
    def remove(self, internal_id: int) -> None:
        pass

    @abstractmethod
    def rebuild(
        self,
        profiles: Sequence[SpeakerProfile],
        revision: int = 0,
        references: Sequence[SpeakerReference] | None = None,
    ) -> None:
        pass

    def save(self) -> None:
        return None

    def load(self) -> None:
        return None


class CandidateSearchBackend(SpeakerSearchBackend):
    def __init__(self, model_key: str, dimension: int, config: SearchConfig | None = None):
        self.model_key = model_key
        self.dimension = dimension
        self.config = config or SearchConfig(metric="cosine")
        self._profiles_by_speaker: dict[str, SpeakerProfile] = {}
        self._profiles_by_internal: dict[int, str] = {}
        self._references_by_speaker: dict[str, list[SpeakerReference]] = {}
        self._references_by_id: dict[int, SpeakerReference] = {}
        self._references_by_internal: dict[int, str] = {}

    @staticmethod
    def _synthetic_references(
        profiles: Sequence[SpeakerProfile],
    ) -> list[SpeakerReference]:
        return [
            SpeakerReference(
                internal_id=item.internal_id,
                speaker_internal_id=item.internal_id,
                speaker_id=item.speaker_id,
                display_name=item.display_name,
                embedding=item.embedding,
                model_key=item.model_key,
                dimension=item.dimension,
                audio_sha256=f"profile:{item.internal_id}",
                source_name="legacy-profile",
                recording_id=None,
                channel_index=0,
                speech_duration_seconds=1.0,
                vad_activity_ratio=1.0,
                clipping_ratio=0.0,
                quality_score=1.0,
                active=True,
            )
            for item in profiles
        ]

    def set_catalog(
        self,
        profiles: Sequence[SpeakerProfile],
        references: Sequence[SpeakerReference] | None,
    ) -> list[SpeakerReference]:
        selected_profiles = list(profiles)
        selected_references = (
            list(references)
            if references is not None
            else self._synthetic_references(selected_profiles)
        )
        self._profiles_by_speaker = {item.speaker_id: item for item in selected_profiles}
        self._profiles_by_internal = {
            item.internal_id: item.speaker_id for item in selected_profiles
        }
        self._references_by_speaker = {}
        self._references_by_id = {}
        self._references_by_internal = {}
        for reference in selected_references:
            self._references_by_speaker.setdefault(reference.speaker_id, []).append(reference)
            self._references_by_id[reference.internal_id] = reference
            self._references_by_internal[reference.internal_id] = reference.speaker_id
        return selected_references

    @abstractmethod
    def _candidate_speakers(self, query: QueryEmbeddingSet, metric: str) -> list[str]:
        pass

    def search(
        self, query: np.ndarray | QueryEmbeddingSet, top_k: int, metric: str | None = None
    ) -> list[SpeakerCandidate]:
        query_set = query if isinstance(query, QueryEmbeddingSet) else query_from_vector(query)
        if query_set.centroid.size != self.dimension:
            from speaker_recognition.exceptions import EmbeddingDimensionMismatchError

            raise EmbeddingDimensionMismatchError(
                f"Query dimension {query_set.centroid.size} does not match index dimension "
                f"{self.dimension}"
            )
        selected_metric = metric or self.config.metric
        speakers = self._candidate_speakers(query_set, selected_metric)
        pool_size = len(speakers)
        candidates: list[SpeakerCandidate] = []
        for speaker_id in speakers:
            profile = self._profiles_by_speaker.get(speaker_id)
            references = self._references_by_speaker.get(speaker_id, [])
            if profile is None or not references:
                continue
            scored = score_speaker(
                query_set,
                profile.embedding,
                references,
                selected_metric,
                self.config,
                sub_centers=profile.sub_centers or None,
            )
            candidates.append(
                SpeakerCandidate(
                    speaker_id=speaker_id,
                    score=scored.score,
                    internal_id=profile.internal_id,
                    metric=selected_metric,
                    score_components=scored.components,
                    reference_evidence=scored.reference_evidence,
                    centroid_evidence=scored.centroid_evidence,
                    reference_count=len(references),
                    candidate_pool_size=pool_size,
                )
            )
        candidates.sort(key=lambda item: (-item.score, item.internal_id or 0, item.speaker_id))
        return candidates[: min(top_k, len(candidates))]
