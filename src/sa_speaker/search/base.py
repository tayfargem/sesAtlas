from abc import ABC, abstractmethod
from collections.abc import Callable, Sequence
from threading import RLock

import numpy as np

from sa_speaker.config import SearchConfig
from sa_speaker.matching import (
    SimhashCoder,
    merge_candidate_terms,
    query_from_vector,
    score_speaker,
)
from sa_speaker.types import (
    QueryEmbeddingSet,
    SpeakerCandidate,
    SpeakerProfile,
    SpeakerReference,
)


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
        self.revision = 0
        self._coder = SimhashCoder(self.config.simhash_bits, self.config.simhash_seed)
        self._profiles_by_speaker: dict[str, SpeakerProfile] = {}
        self._profiles_by_internal: dict[int, str] = {}
        self._references_by_speaker: dict[str, list[SpeakerReference]] = {}
        self._references_by_id: dict[int, SpeakerReference] = {}
        self._references_by_internal: dict[int, str] = {}
        self._speaker_reference_matrices: dict[str, np.ndarray] = {}
        self._speaker_reference_codes: dict[str, np.ndarray | None] = {}
        self._lock = RLock()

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
        self._speaker_reference_matrices = {}
        self._speaker_reference_codes = {}
        for spk_id, ref_list in self._references_by_speaker.items():
            if ref_list:
                mat = np.ascontiguousarray(
                    np.stack([r.embedding for r in ref_list]), dtype=np.float32
                )
                self._speaker_reference_matrices[spk_id] = mat
                self._speaker_reference_codes[spk_id] = (
                    self._coder.codes(mat) if self._coder is not None else None
                )
        return selected_references

    @abstractmethod
    def _candidate_speakers(self, query: QueryEmbeddingSet, metric: str) -> list[str]:
        pass

    def _rank_speakers(
        self,
        reference_term: Callable[[str], float | None],
        centroid_term: Callable[[str], float | None],
    ) -> list[str]:
        """Merge the per-speaker retrieval terms and rank the candidate pool."""
        speakers = set(self._profiles_by_speaker) | set(self._references_by_speaker)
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

    def search(
        self, query: np.ndarray | QueryEmbeddingSet, top_k: int, metric: str | None = None
    ) -> list[SpeakerCandidate]:
        query_set = query if isinstance(query, QueryEmbeddingSet) else query_from_vector(query)
        if query_set.centroid.size != self.dimension:
            from sa_core.exceptions import EmbeddingDimensionMismatchError

            raise EmbeddingDimensionMismatchError(
                f"Query dimension {query_set.centroid.size} does not match index dimension "
                f"{self.dimension}"
            )
        selected_metric = metric or self.config.metric
        speakers = self._candidate_speakers(query_set, selected_metric)
        pool_size = len(speakers)
        candidates: list[SpeakerCandidate] = []
        # The rerank reads the profile/reference maps that the mutators swap
        # under this same lock (a concurrent enrollment rebuild); without
        # holding it, a search can observe a half-swapped catalog — an
        # enrolled speaker whose references are momentarily empty is silently
        # dropped from the results. The lock is reentrant, so this does not
        # nest with the acquisition inside _candidate_speakers.
        with self._lock:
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
                    coder=self._coder,
                    reference_matrix=self._speaker_reference_matrices.get(speaker_id),
                    reference_codes=self._speaker_reference_codes.get(speaker_id),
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
