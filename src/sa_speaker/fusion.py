"""Score-level fusion for multi-model speaker verification and identification.

Score fusion combines independent confidence scores from multiple acoustic embedding
models (by default CAM++ and ReDimNet2) operating in their respective embedding
spaces. Rather than concatenating mismatched vector spaces, each model computes
similarities against its own enrolled profiles, and the resulting score distributions
are fused linearly or via logistic calibration.
"""

from __future__ import annotations

import math
from time import perf_counter
from typing import Any

import numpy as np

from sa_core.types import SpeechSegment
from sa_speaker.config import ScoreFusionConfig
from sa_speaker.identification import decide_identity
from sa_speaker.types import (
    QueryEmbeddingSet,
    SpeakerCandidate,
    SpeakerProfile,
    SpeakerReference,
    SpeakerResult,
    VerificationResult,
)


def _sigmoid(x: float) -> float:
    """Numerically stable sigmoid function."""
    if not math.isfinite(x):
        return float("nan")
    if x >= 50.0:
        return 1.0
    if x <= -50.0:
        return 0.0
    return 1.0 / (1.0 + math.exp(-x))


def fuse_scores(scores: dict[str, float], config: ScoreFusionConfig) -> float:
    """Fuse similarity scores from multiple models according to config.

    Args:
        scores: Mapping of model name (e.g. "campplus", "redimnet2") to float similarity.
        config: Score fusion configuration with method, models, and weights.

    Returns:
        Fused scalar similarity score in [-1.0, 1.0] or [0.0, 1.0].
    """
    if not scores:
        return float("nan")

    # If any score is NaN/Inf, propagate NaN immediately for safety
    for val in scores.values():
        if not np.isfinite(val):
            return float("nan")

    method = config.method

    if method == "weighted_mean":
        total_weight = 0.0
        weighted_sum = 0.0
        for m, score in scores.items():
            w = config.weights.get(m, 1.0 / max(1, len(scores)))
            weighted_sum += w * score
            total_weight += w
        if total_weight <= 0.0:
            return float(np.mean(list(scores.values())))
        return float(weighted_sum / total_weight)

    if method == "logistic":
        # z = beta_0 + sum(beta_m * score_m)
        z = config.logistic_intercept
        for m, score in scores.items():
            coef = config.logistic_coefficients.get(m, 1.0)
            z += coef * score
        return _sigmoid(z)

    if method == "min":
        return float(min(scores.values()))

    if method == "max":
        return float(max(scores.values()))

    raise ValueError(f"Unsupported score fusion method: {method!r}")


def fuse_candidate_scores(
    candidates_by_model: dict[str, list[SpeakerCandidate]],
    config: ScoreFusionConfig,
    fallback_scores: dict[tuple[str, str], float] | None = None,
) -> list[SpeakerCandidate]:
    """Fuse candidate speaker rankings from multiple search backends.

    Args:
        candidates_by_model: Mapping of model name to list of candidate speakers.
        config: Score fusion configuration.
        fallback_scores: Optional dictionary of (model_name, speaker_id) -> score for
            candidates retrieved by one model but not ranked in top-K by another.

    Returns:
        List of fused SpeakerCandidate instances sorted descending by fused score.
    """
    if not candidates_by_model:
        return []

    # Map (model, speaker_id) -> SpeakerCandidate
    model_candidate_map: dict[str, dict[str, SpeakerCandidate]] = {}
    all_speaker_ids: set[str] = set()
    model_min_scores: dict[str, float] = {}

    for model_name, cand_list in candidates_by_model.items():
        by_spk: dict[str, SpeakerCandidate] = {}
        min_s = float("inf")
        for cand in cand_list:
            by_spk[cand.speaker_id] = cand
            all_speaker_ids.add(cand.speaker_id)
            if cand.score < min_s:
                min_s = cand.score
        model_candidate_map[model_name] = by_spk
        model_min_scores[model_name] = min_s if min_s != float("inf") else 0.0

    fused_candidates: list[SpeakerCandidate] = []
    pool_size = len(all_speaker_ids)

    for spk_id in all_speaker_ids:
        spk_scores: dict[str, float] = {}
        ref_evidences: list[float] = []
        cen_evidences: list[float] = []
        internal_id: int | None = None
        metric = "fused"

        for model_name in config.models:
            m_cand = model_candidate_map.get(model_name, {}).get(spk_id)
            if m_cand is not None:
                spk_scores[model_name] = m_cand.score
                if m_cand.reference_evidence is not None:
                    ref_evidences.append(m_cand.reference_evidence)
                if m_cand.centroid_evidence is not None:
                    cen_evidences.append(m_cand.centroid_evidence)
                if internal_id is None and m_cand.internal_id is not None:
                    internal_id = m_cand.internal_id
                metric = m_cand.metric
            else:
                # Check explicit fallback, or fallback to min model score / 0.0
                fb = None
                if fallback_scores and (model_name, spk_id) in fallback_scores:
                    fb = fallback_scores[(model_name, spk_id)]
                if fb is not None:
                    spk_scores[model_name] = fb
                else:
                    spk_scores[model_name] = model_min_scores.get(model_name, 0.0)

        fused_score = fuse_scores(spk_scores, config)
        fused_ref_ev = float(np.mean(ref_evidences)) if ref_evidences else None
        fused_cen_ev = float(np.mean(cen_evidences)) if cen_evidences else None

        score_components: dict[str, Any] = {
            "fusion_method": config.method,
            "fused_score": fused_score,
        }
        for m, s in spk_scores.items():
            score_components[f"{m}_score"] = s

        fused_candidates.append(
            SpeakerCandidate(
                speaker_id=spk_id,
                score=fused_score,
                internal_id=internal_id,
                metric=metric,
                score_components=score_components,
                reference_evidence=fused_ref_ev,
                centroid_evidence=fused_cen_ev,
                reference_count=len(ref_evidences),
                candidate_pool_size=pool_size,
            )
        )

    fused_candidates.sort(key=lambda c: c.score, reverse=True)
    return fused_candidates


class FusedSpeakerVerifier:
    """Performs 1:1 speaker verification by fusing scores from multiple models."""

    def __init__(
        self,
        verifiers: dict[str, Any],
        config: ScoreFusionConfig,
    ):
        self.verifiers = verifiers
        self.config = config

    def verify(
        self,
        speaker_id: str,
        query_sets: dict[str, QueryEmbeddingSet | np.ndarray] | QueryEmbeddingSet | np.ndarray,
        profiles: dict[str, SpeakerProfile],
        references: dict[str, list[SpeakerReference]] | None = None,
        metric: str | None = None,
    ) -> VerificationResult:
        if isinstance(query_sets, dict):
            q_map = query_sets
        elif isinstance(query_sets, QueryEmbeddingSet) and query_sets.model_query_sets:
            q_map = query_sets.model_query_sets
        else:
            q_map = {m: query_sets for m in self.config.models}

        model_scores: dict[str, float] = {}
        primary_threshold = 0.54
        primary_metric = "cosine"
        components: dict[str, Any] = {"fusion_method": self.config.method}

        for model_name in self.config.models:
            verifier = self.verifiers.get(model_name)
            query = q_map.get(model_name)
            profile = profiles.get(model_name)
            if verifier is None or query is None or profile is None:
                continue
            refs = references.get(model_name) if references else None
            res = verifier.verify(speaker_id, query, profile, refs, metric)
            model_scores[model_name] = res.similarity if res.similarity is not None else 0.0
            components[f"{model_name}_score"] = res.similarity
            components[f"{model_name}_decision"] = res.decision
            primary_threshold = res.threshold
            primary_metric = res.metric

        fused_score = fuse_scores(model_scores, self.config)
        components["fused_score"] = fused_score
        components["model_scores"] = model_scores

        decision = (
            "ACCEPT" if np.isfinite(fused_score) and fused_score >= primary_threshold else "REJECT"
        )

        return VerificationResult(
            speaker_id=speaker_id,
            decision=decision,
            similarity=fused_score,
            threshold=primary_threshold,
            metric=primary_metric,
            score_components=components,
        )


class FusedSpeakerIdentifier:
    """Performs 1:N speaker identification by fusing candidate retrieval scores."""

    def __init__(
        self,
        identifiers: dict[str, Any],
        config: ScoreFusionConfig,
        top_k: int = 5,
        default_metric: str = "hybrid",
        open_set: bool = True,
    ):
        self.identifiers = identifiers
        self.config = config
        self.top_k = top_k
        self.default_metric = default_metric
        self.open_set = open_set

    def identify_timed(
        self,
        query_sets: dict[str, QueryEmbeddingSet | np.ndarray] | QueryEmbeddingSet | np.ndarray,
        label: str,
        segments: list[SpeechSegment],
        metric: str | None = None,
    ) -> tuple[SpeakerResult, float, float]:
        search_start = perf_counter()
        selected_metric = metric or self.default_metric

        if isinstance(query_sets, dict):
            q_map = query_sets
        elif isinstance(query_sets, QueryEmbeddingSet) and query_sets.model_query_sets:
            q_map = query_sets.model_query_sets
        else:
            q_map = {m: query_sets for m in self.config.models}

        candidates_by_model: dict[str, list[SpeakerCandidate]] = {}
        for model_name in self.config.models:
            identifier = self.identifiers.get(model_name)
            query = q_map.get(model_name)
            if identifier is not None and query is not None:
                candidates_by_model[model_name] = identifier.search.search(
                    query, self.top_k, selected_metric
                )

        fused_candidates = fuse_candidate_scores(candidates_by_model, self.config)
        search_ms = (perf_counter() - search_start) * 1000

        decision_start = perf_counter()
        # Retrieve primary identifier's thresholds for consistency
        primary_identifier = next(iter(self.identifiers.values()))
        profile = primary_identifier.config.profile_for(selected_metric)

        identity, decision, reason = decide_identity(
            fused_candidates,
            self.open_set,
            profile.similarity_threshold,
            profile.min_top1_top2_margin,
        )

        top_cand = fused_candidates[0] if fused_candidates else None
        result = SpeakerResult(
            speaker_label=label,
            identity=identity,
            decision=decision,
            similarity=top_cand.score if top_cand else None,
            speech_duration_seconds=sum(item.duration_seconds for item in segments),
            candidates=fused_candidates,
            segments=segments,
            reason=reason,
            metric=selected_metric,
            score_components=top_cand.score_components if top_cand else {},
            candidate_pool_size=top_cand.candidate_pool_size if top_cand else 0,
            reference_evidence=top_cand.reference_evidence if top_cand else None,
            centroid_evidence=top_cand.centroid_evidence if top_cand else None,
            threshold=profile.similarity_threshold,
        )
        decision_ms = (perf_counter() - decision_start) * 1000
        return result, search_ms, decision_ms

    def identify(
        self,
        query_sets: dict[str, QueryEmbeddingSet | np.ndarray],
        label: str,
        segments: list[SpeechSegment],
        metric: str | None = None,
    ) -> SpeakerResult:
        result, _, _ = self.identify_timed(query_sets, label, segments, metric)
        return result
