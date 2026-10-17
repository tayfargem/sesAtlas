"""Speaker identification and verification against the enrolled catalog.

``SpeakerIdentifier`` resolves an unknown query embedding to a known speaker
using the configured search backend plus open-set decision rules
(:func:`decide_identity`). ``SpeakerVerifier`` performs a one-to-one
accept/reject check against a single speaker's references.
"""

from time import perf_counter

import numpy as np

from sa_core.types import SpeechSegment
from sa_speaker.config import (
    IdentificationConfig,
    SearchConfig,
    VerificationConfig,
)
from sa_speaker.matching import query_from_vector, score_speaker
from sa_speaker.search.base import SpeakerSearchBackend
from sa_speaker.types import (
    QueryEmbeddingSet,
    SpeakerCandidate,
    SpeakerProfile,
    SpeakerReference,
    SpeakerResult,
    VerificationResult,
)


def decide_identity(
    candidates: list[SpeakerCandidate],
    open_set: bool,
    threshold: float,
    min_margin: float,
) -> tuple[str | None, str, str | None]:
    if not candidates:
        return None, "UNKNOWN", "NO_CANDIDATES"
    top = candidates[0]
    if not open_set:
        return top.speaker_id, "MATCH", None
    if top.score < threshold:
        return None, "UNKNOWN", "BELOW_THRESHOLD"
    if len(candidates) > 1 and top.score - candidates[1].score < min_margin:
        return None, "UNKNOWN", "INSUFFICIENT_MARGIN"
    return top.speaker_id, "MATCH", None


class SpeakerIdentifier:
    def __init__(
        self,
        search: SpeakerSearchBackend,
        config: IdentificationConfig,
        top_k: int,
        enabled: bool = True,
        default_metric: str = "cosine",
    ):
        self.search = search
        self.config = config
        self.top_k = top_k
        self.enabled = enabled
        self.default_metric = default_metric

    def identify(
        self,
        embedding: np.ndarray | QueryEmbeddingSet,
        label: str,
        segments: list[SpeechSegment],
        metric: str | None = None,
    ) -> SpeakerResult:
        result, _, _ = self.identify_timed(embedding, label, segments, metric)
        return result

    def identify_timed(
        self,
        embedding: np.ndarray | QueryEmbeddingSet,
        label: str,
        segments: list[SpeechSegment],
        metric: str | None = None,
    ) -> tuple[SpeakerResult, float, float]:
        if not self.enabled:
            return (
                SpeakerResult(
                    speaker_label=label,
                    identity=None,
                    decision="NOT_RUN",
                    similarity=None,
                    speech_duration_seconds=sum(item.duration_seconds for item in segments),
                    segments=segments,
                    reason="IDENTIFICATION_DISABLED",
                ),
                0.0,
                0.0,
            )
        search_start = perf_counter()
        selected_metric = metric or self.default_metric
        candidates = self.search.search(embedding, self.top_k, selected_metric)
        search_ms = (perf_counter() - search_start) * 1000
        decision_start = perf_counter()
        profile = self.config.profile_for(selected_metric)
        identity, decision, reason = decide_identity(
            candidates,
            self.config.open_set,
            profile.similarity_threshold,
            profile.min_top1_top2_margin,
        )
        result = SpeakerResult(
            speaker_label=label,
            identity=identity,
            decision=decision,
            similarity=candidates[0].score if candidates else None,
            speech_duration_seconds=sum(item.duration_seconds for item in segments),
            candidates=candidates,
            segments=segments,
            reason=reason,
            metric=selected_metric,
            score_components=candidates[0].score_components if candidates else {},
            candidate_pool_size=(candidates[0].candidate_pool_size if candidates else 0),
            reference_evidence=(candidates[0].reference_evidence if candidates else None),
            centroid_evidence=(candidates[0].centroid_evidence if candidates else None),
            threshold=profile.similarity_threshold,
        )
        decision_ms = (perf_counter() - decision_start) * 1000
        return result, search_ms, decision_ms


class SpeakerVerifier:
    def __init__(
        self,
        config: VerificationConfig | float | None = None,
        search_config: SearchConfig | None = None,
        default_metric: str = "cosine",
        *,
        threshold: float | None = None,
    ):
        if threshold is not None:
            config = threshold
        if config is None:
            config = VerificationConfig()
        self.config = (
            config
            if isinstance(config, VerificationConfig)
            else VerificationConfig(similarity_threshold=float(config))
        )
        self.search_config = search_config or SearchConfig(metric="cosine")
        self.default_metric = default_metric

    @staticmethod
    def _profile_reference(profile: SpeakerProfile) -> SpeakerReference:
        return SpeakerReference(
            internal_id=profile.internal_id,
            speaker_internal_id=profile.internal_id,
            speaker_id=profile.speaker_id,
            display_name=profile.display_name,
            embedding=profile.embedding,
            model_key=profile.model_key,
            dimension=profile.dimension,
            audio_sha256=f"profile:{profile.internal_id}",
            source_name="legacy-profile",
            recording_id=None,
            channel_index=0,
            speech_duration_seconds=1.0,
            vad_activity_ratio=1.0,
            clipping_ratio=0.0,
            quality_score=1.0,
            active=True,
        )

    def verify(
        self,
        speaker_id: str,
        query: np.ndarray | QueryEmbeddingSet,
        profile: SpeakerProfile,
        references: list[SpeakerReference] | None = None,
        metric: str | None = None,
    ) -> VerificationResult:
        selected_metric = metric or self.default_metric
        query_set = query if isinstance(query, QueryEmbeddingSet) else query_from_vector(query)
        scored = score_speaker(
            query_set,
            profile.embedding,
            references or [self._profile_reference(profile)],
            selected_metric,
            self.search_config,
            sub_centers=profile.sub_centers or None,
        )
        threshold = self.config.threshold_for(selected_metric)
        return VerificationResult(
            speaker_id=speaker_id,
            decision="ACCEPT" if scored.score >= threshold else "REJECT",
            similarity=scored.score,
            threshold=threshold,
            metric=selected_metric,
            score_components=scored.components,
            reference_evidence=scored.reference_evidence,
            centroid_evidence=scored.centroid_evidence,
        )
