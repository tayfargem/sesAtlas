"""Shared catalog-coherence reporting for the speaker library.

A single implementation builds a health report over the catalog so the
library management UI (Bütünlük tab), a simple one-off query and the CLI can
all consume the exact same data: ``GET /v1/coherence`` is a thin wrapper over
:func:`build_coherence_report`.

Checks are independent and selectable by name so a cheap status query can skip
expensive ones (duplicates requires a search pass over every active speaker).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from sa_speaker.config import (
    SpeakerSettings,
    compute_fingerprint,
    extract_extraction_config,
)
from sa_speaker.embedding.registry import known_embedding_models
from sa_speaker.enrollment.dedup import (
    detect_duplicates,
    serialize_duplicate_cluster,
    serialize_duplicate_pair,
)
from sa_speaker.persistence.speaker_repository import SpeakerRepository
from sa_speaker.search.base import SpeakerSearchBackend

Severity = Literal["info", "warn", "crit"]

ALL_CHECKS: frozenset[str] = frozenset({"config", "duplicates", "thinSpeakers", "coverage"})

# Thresholds and phrasing that surface inside the report issues.
ACTION_RE_ENROLL = "re-enroll"
ACTION_MERGE = "merge"


@dataclass(slots=True)
class CoherenceIssue:
    """One reportable finding with an optional suggested action."""

    kind: str
    severity: Severity
    speaker_ids: list[str] = field(default_factory=list)
    detail: str = ""
    action: str | None = None

    def serialize(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "severity": self.severity,
            "speakerIds": list(self.speaker_ids),
            "detail": self.detail,
            "action": self.action,
        }


def mismatched_speaker_ids(
    repository: SpeakerRepository,
    model_key: str,
    current_fingerprint: str,
) -> list[str]:
    """Active speakers whose references were enrolled under another config.

    ``model_key`` scopes the scan to the active embedding model; only active
    references of active speakers are considered.
    """
    mismatched: set[str] = set()
    for reference in repository.list_references(model_key, active_only=True):
        if reference.config_fingerprint and reference.config_fingerprint != current_fingerprint:
            mismatched.add(reference.speaker_id)
    return sorted(mismatched)


def current_extraction_fingerprint(config: SpeakerSettings) -> str:
    """Fingerprint of the embedding-affecting parameters in ``config``."""
    return compute_fingerprint(extract_extraction_config(config))


def extraction_config_diff(
    stored: dict[str, Any] | None, current: dict[str, Any]
) -> list[dict[str, Any]]:
    """Per-key comparison of a stored extraction config against the running one.

    :func:`mismatched_speaker_ids` answers whether a speaker disagrees with the
    running configuration; this answers *which parameters* disagree, which is what
    an operator needs before deciding to re-enroll. Keys stored but no longer
    configured are reported too, with no current value, so removing a setting is
    visible rather than silently ignored.
    """
    if stored is None:
        return []
    return [
        {
            "key": key,
            "stored": stored.get(key),
            "current": current.get(key),
            "matches": stored.get(key) == current.get(key),
        }
        for key in sorted(set(stored) | set(current))
    ]


def build_coherence_report(
    repository: SpeakerRepository,
    search: SpeakerSearchBackend,
    config: SpeakerSettings,
    *,
    model_key: str,
    checks: set[str] | None = None,
    min_active_references: int = 2,
) -> dict[str, Any]:
    """Build the shared catalog coherence report.

    ``checks`` selects which independent checks to run (default: all). Each
    selected check contributes a ``checks.<name>`` payload plus zero or more
    items in the flat ``issues`` list so generic renderers work over the same
    shape regardless of which checks ran.
    """
    selected = set(checks) if checks else set(ALL_CHECKS)
    unknown = selected - ALL_CHECKS
    if unknown:
        raise ValueError(f"Unknown coherence check(s): {', '.join(sorted(unknown))}")

    issues: list[CoherenceIssue] = []
    checks_payload: dict[str, Any] = {}

    if "config" in selected:
        fingerprint = current_extraction_fingerprint(config)
        mismatched = mismatched_speaker_ids(repository, model_key, fingerprint)
        checks_payload["config"] = {
            "currentFingerprint": fingerprint,
            "count": len(mismatched),
            "speakerIds": mismatched,
        }
        if mismatched:
            issues.append(
                CoherenceIssue(
                    kind="CONFIG_MISMATCH",
                    severity="warn",
                    speaker_ids=mismatched,
                    detail=(
                        "Bu konuşmacılar mevcut ayarlardan farklı bir ayarla kaydedilmiş; "
                        "kimlik tanıma doğruluğu etkilenebilir."
                    ),
                    action=ACTION_RE_ENROLL,
                )
            )

    if "duplicates" in selected:
        management = config.speaker_management
        enabled = management.dedup_enabled and config.search.enabled
        if not enabled:
            checks_payload["duplicates"] = {
                "enabled": False,
                "catalogSize": 0,
                "autoMergeCandidates": [],
                "suggestions": [],
            }
        else:
            profiles = repository.list_profiles(model_key)
            references = repository.list_references(model_key)
            clusters, suggestions = detect_duplicates(profiles, references, search, management)
            metric = (
                management.dedup_metric
                if management.dedup_metric != "auto"
                else search.config.metric
            )
            duplicate_threshold = management.duplicate_score_threshold
            suggestion_threshold = management.suggestion_score_threshold
            checks_payload["duplicates"] = {
                "enabled": True,
                "modelKey": model_key,
                "metric": metric,
                "duplicateThreshold": duplicate_threshold,
                "suggestionThreshold": suggestion_threshold,
                "catalogSize": len(profiles),
                "autoMergeCandidates": [
                    serialize_duplicate_cluster(cluster) for cluster in clusters
                ],
                "suggestions": [serialize_duplicate_pair(pair) for pair in suggestions],
            }
            for cluster in clusters:
                issues.append(
                    CoherenceIssue(
                        kind="DUPLICATE_CLUSTER",
                        severity="warn",
                        speaker_ids=list(cluster.members),
                        detail=(
                            f"Birbirine çok benzeyen {len(cluster.members)} konuşmacı "
                            f"(eşik ≥{duplicate_threshold:.2f}) tek kayıtta birleştirilebilir."
                        ),
                        action=ACTION_MERGE,
                    )
                )
            if suggestions:
                issues.append(
                    CoherenceIssue(
                        kind="DUPLICATE_SUGGESTION",
                        severity="info",
                        speaker_ids=[pair.source_id for pair in suggestions],
                        detail=(
                            f"{len(suggestions)} çift manuel birleştirme için aday "
                            f"({suggestion_threshold:.2f}–{duplicate_threshold:.2f} aralığı)."
                        ),
                        action=ACTION_MERGE,
                    )
                )

    thin_speakers: list[dict[str, Any]] = []
    if "thinSpeakers" in selected or "coverage" in selected:
        profiles = repository.list_profiles(model_key)
        thin_speakers = [
            {
                "speakerId": profile.speaker_id,
                "displayName": profile.display_name,
                "referenceCount": int(profile.reference_count),
            }
            for profile in profiles
            if int(profile.reference_count) < max(1, min_active_references)
        ]
    if "thinSpeakers" in selected:
        checks_payload["thinSpeakers"] = {
            "minReferences": max(1, min_active_references),
            "speakers": thin_speakers,
            "count": len(thin_speakers),
        }
        if thin_speakers:
            issues.append(
                CoherenceIssue(
                    kind="THIN_SPEAKER",
                    severity="info",
                    speaker_ids=[item["speakerId"] for item in thin_speakers],
                    detail=(
                        f"Bu konuşmacıların {max(1, min_active_references)}'den az aktif "
                        "referansı var; daha fazla kayıt isabeti artırabilir."
                    ),
                    action=ACTION_RE_ENROLL,
                )
            )

    if "coverage" in selected:
        per_model: dict[str, int] = {}
        for models in repository.list_speaker_model_stats().values():
            for model in models:
                per_model[model["model_key"]] = per_model.get(model["model_key"], 0) + 1
        known_keys = {item["key"] for item in known_embedding_models()}
        missing = sorted(known_keys - set(per_model))
        checks_payload["coverage"] = {
            "perModelSpeakerCounts": {key: per_model[key] for key in sorted(per_model)},
            "missingModelKeys": missing,
        }

    profiles = repository.list_profiles(model_key)
    return {
        "status": "ISSUES" if issues else "OK",
        "modelKey": model_key,
        "catalogSize": len(profiles),
        "checks": checks_payload,
        "issues": [issue.serialize() for issue in issues],
    }
