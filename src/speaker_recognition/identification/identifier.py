from time import perf_counter

import numpy as np

from speaker_recognition.config.models import IdentificationConfig
from speaker_recognition.domain.models import SpeakerResult, SpeechSegment
from speaker_recognition.search.base import SpeakerSearchBackend

from .open_set import decide_identity


class SpeakerIdentifier:
    def __init__(
        self,
        search: SpeakerSearchBackend,
        config: IdentificationConfig,
        top_k: int,
        enabled: bool = True,
    ):
        self.search = search
        self.config = config
        self.top_k = top_k
        self.enabled = enabled

    def identify(
        self,
        embedding: np.ndarray,
        label: str,
        segments: list[SpeechSegment],
    ) -> SpeakerResult:
        result, _, _ = self.identify_timed(embedding, label, segments)
        return result

    def identify_timed(
        self,
        embedding: np.ndarray,
        label: str,
        segments: list[SpeechSegment],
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
        candidates = self.search.search(embedding, self.top_k)
        search_ms = (perf_counter() - search_start) * 1000
        decision_start = perf_counter()
        identity, decision, reason = decide_identity(
            candidates,
            self.config.open_set,
            self.config.similarity_threshold,
            self.config.min_top1_top2_margin,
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
        )
        decision_ms = (perf_counter() - decision_start) * 1000
        return result, search_ms, decision_ms
