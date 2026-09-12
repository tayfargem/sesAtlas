import numpy as np

from speaker_recognition.config.models import SearchConfig, VerificationConfig
from speaker_recognition.domain.models import (
    QueryEmbeddingSet,
    SpeakerProfile,
    SpeakerReference,
    VerificationResult,
)
from speaker_recognition.matching import query_from_vector, score_speaker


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
