import json
from hashlib import sha256
from pathlib import Path

from speaker_recognition.config.models import ApplicationConfig
from speaker_recognition.exceptions import SearchIndexMismatchError

SCORING_VERSION = 2


def calibration_scope(config: ApplicationConfig, model_key: str) -> dict:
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


def calibration_fingerprint(config: ApplicationConfig, model_key: str) -> str:
    payload = json.dumps(
        calibration_scope(config, model_key), sort_keys=True, separators=(",", ":")
    )
    return sha256(payload.encode("utf-8")).hexdigest()


def apply_calibration(config: ApplicationConfig, model_key: str) -> bool:
    path = Path(config.paths.calibration)
    if not path.is_file():
        if config.search.require_calibration:
            raise SearchIndexMismatchError(f"Matching calibration artifact is missing: {path}")
        return False
    report = json.loads(path.read_text(encoding="utf-8"))
    expected = calibration_fingerprint(config, model_key)
    if report.get("fingerprint") != expected:
        if config.search.require_calibration:
            raise SearchIndexMismatchError(
                "Matching calibration fingerprint does not match the active scoring configuration"
            )
        return False
    for metric, values in report.get("metrics", {}).items():
        if metric not in config.identification.metric_profiles:
            continue
        threshold = float(values["targetFarThreshold"])
        config.identification.metric_profiles[metric].similarity_threshold = threshold
        config.verification.metric_profiles[metric].similarity_threshold = threshold
        if metric == "cosine":
            # Cosine consumes the top-level compatibility fields: both
            # IdentificationConfig.profile_for("cosine") and
            # VerificationConfig.threshold_for("cosine") read them, never the
            # metric profile entry. Mirror the calibrated limit there too.
            config.identification.similarity_threshold = threshold
            config.verification.similarity_threshold = threshold
    return True
