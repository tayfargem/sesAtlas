from time import perf_counter

import numpy as np

from speaker_recognition.config.models import IdentificationConfig
from speaker_recognition.domain.models import QueryEmbeddingSet, SpeakerResult, SpeechSegment
from speaker_recognition.search.base import SpeakerSearchBackend

from .open_set import decide_identity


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
        try:
            candidates = self.search.search(embedding, self.top_k, selected_metric)
        except TypeError:
            candidates = self.search.search(embedding, self.top_k)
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
        )
        decision_ms = (perf_counter() - decision_start) * 1000
        return result, search_ms, decision_ms
