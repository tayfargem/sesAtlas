import json
import logging
from hashlib import sha256
from pathlib import Path
from typing import Any

from sa_core.exceptions import SearchIndexMismatchError
from sa_speaker.config import SpeakerSettings, copy_settings

SCORING_VERSION = 3

logger = logging.getLogger("sa_speaker.calibration")


def calibration_scope(config: SpeakerSettings, model_key: str) -> dict:
    return {
        "scoringVersion": SCORING_VERSION,
        "modelKey": model_key,
        "windowSeconds": config.embedding.window_seconds,
        "windowHopSeconds": config.embedding.window_hop_seconds,
        "maxQueryWindows": config.embedding.max_query_windows,
        "maxActiveReferences": config.enrollment.max_active_references,
        "qualitySelectionWeight": config.enrollment.quality_selection_weight,
        "diversitySelectionWeight": config.enrollment.diversity_selection_weight,
        "rerankTopM": config.search.rerank_top_m,
        "referenceEvidenceWeight": config.search.reference_evidence_weight,
        "centroidEvidenceWeight": config.search.centroid_evidence_weight,
        "simhashBits": config.search.simhash_bits,
        "simhashSeed": config.search.simhash_seed,
        "l2Transform": config.search.l2_transform,
        "durationSaturationSeconds": config.search.duration_saturation_seconds,
        "hybridCosineWeight": config.search.hybrid.cosine_weight,
        "hybridHammingWeight": config.search.hybrid.hamming_weight,
        "scoreCalibrationEnabled": config.search.score_calibration.enabled,
        "scoreCalibrationSigmoidA": config.search.score_calibration.sigmoid_a,
        "scoreCalibrationSigmoidB": config.search.score_calibration.sigmoid_b,
        "scoreCalibrationMetricProfiles": {
            metric: profile.model_dump()
            for metric, profile in config.search.score_calibration.metric_profiles.items()
        },
        "vadActivityWeight": config.search.vad_activity_weight,
        "snrWeight": config.search.snr_weight,
        "snrSaturationDb": config.search.snr_saturation_db,
    }


def calibration_fingerprint(config: SpeakerSettings, model_key: str) -> str:
    payload = json.dumps(
        calibration_scope(config, model_key), sort_keys=True, separators=(",", ":")
    )
    return sha256(payload.encode("utf-8")).hexdigest()


def apply_calibration(config: SpeakerSettings, model_key: str) -> tuple[SpeakerSettings, bool]:
    """Adopt the artifact's calibrated thresholds, as a derived settings tree.

    Returns the settings to use (a copy with the calibrated limits when the
    artifact matches, ``config`` unchanged otherwise) and whether the artifact
    was applied. The trees are frozen, so the calibrated limits can no longer
    leak into the caller's tree behind its back — the engine adopts the
    returned tree instead.
    """
    path = Path(config.paths.calibration)
    if not path.is_file():
        if config.search.require_calibration:
            raise SearchIndexMismatchError(f"Matching calibration artifact is missing: {path}")
        return config, False
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(report, dict):
            raise ValueError("artifact root is not a JSON object")
    except (OSError, ValueError) as exc:
        # A malformed artifact is corruption, not staleness: fail loudly with
        # the path and reason instead of a raw JSONDecodeError/KeyError, and
        # regardless of require_calibration — silently ignoring garbage would
        # hide the loss of every calibrated threshold.
        raise SearchIndexMismatchError(
            f"Matching calibration artifact at {path} is malformed: {exc}"
        ) from exc
    expected = calibration_fingerprint(config, model_key)
    if report.get("fingerprint") != expected:
        if config.search.require_calibration:
            raise SearchIndexMismatchError(
                "Matching calibration fingerprint does not match the active scoring configuration"
            )
        return config, False
    metrics = report.get("metrics")
    if not isinstance(metrics, dict):
        raise SearchIndexMismatchError(
            f"Matching calibration artifact at {path} is malformed: missing the 'metrics' object"
        )
    identification_profiles = dict(config.identification.metric_profiles)
    verification_profiles = dict(config.verification.metric_profiles)
    identification_extra: dict[str, Any] = {}
    verification_extra: dict[str, Any] = {}
    for metric, values in metrics.items():
        if metric not in config.identification.metric_profiles:
            continue
        try:
            threshold = float(values["targetFarThreshold"])
        except (KeyError, TypeError, ValueError) as exc:
            raise SearchIndexMismatchError(
                f"Matching calibration artifact at {path} has no numeric "
                f"'targetFarThreshold' for metric '{metric}': {exc}"
            ) from exc
        logger.info(
            "calibration_override metric=%s yaml_threshold=%.4f calibrated_threshold=%.4f "
            "artifact=%s",
            metric,
            config.identification.metric_profiles[metric].similarity_threshold,
            threshold,
            path,
        )
        identification_profiles[metric] = identification_profiles[metric].model_copy(
            update={"similarity_threshold": threshold}
        )
        verification_profiles[metric] = verification_profiles[metric].model_copy(
            update={"similarity_threshold": threshold}
        )
        if metric == "cosine":
            # Cosine consumes the top-level compatibility fields: both
            # IdentificationConfig.profile_for("cosine") and
            # VerificationConfig.threshold_for("cosine") read them, never the
            # metric profile entry. Mirror the calibrated limit there too.
            identification_extra["similarity_threshold"] = threshold
            verification_extra["similarity_threshold"] = threshold
    return (
        copy_settings(
            config,
            update={
                "identification": config.identification.model_copy(
                    update={"metric_profiles": identification_profiles, **identification_extra}
                ),
                "verification": config.verification.model_copy(
                    update={"metric_profiles": verification_profiles, **verification_extra}
                ),
            },
        ),
        True,
    )
