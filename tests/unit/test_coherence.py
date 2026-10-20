"""Unit tests for the shared catalog-coherence report (0.15.0).

Covers :func:`build_coherence_report` and its helpers: config-mismatch
detection reusing the repository fingerprints, duplicate clusters via
:func:`detect_duplicates`, thin-speaker reporting and per-model coverage,
plus check-name validation and the report shape used by ``/v1/coherence`` and
the library Bütünlük tab.
"""

import numpy as np
import pytest
from config_factory import updated

from sa_speaker.config import SearchConfig
from sa_speaker.enrollment.coherence import (
    ALL_CHECKS,
    build_coherence_report,
    current_extraction_fingerprint,
    mismatched_speaker_ids,
)
from sa_speaker.persistence import SpeakerRepository
from sa_speaker.search.numpy_search import NumPySearchBackend

MODEL_KEY = "unit_coherence"


def _backend(search_config: SearchConfig) -> NumPySearchBackend:
    return NumPySearchBackend(MODEL_KEY, 2, search_config)


def _seed(
    repository: SpeakerRepository,
    identity: str,
    embedding: np.ndarray,
    ref_count: int,
    fingerprint: str | None = None,
) -> None:
    """Insert references plus a profile so the catalog mirrors real enrollments."""
    for index in range(ref_count):
        repository.add_reference(
            identity,
            None,
            MODEL_KEY,
            embedding,
            audio_sha256=f"sha:{identity}:{index}",
            source_name="tone.wav",
            recording_id=None,
            channel_index=0,
            speech_duration_seconds=5.0,
            vad_activity_ratio=1.0,
            clipping_ratio=0.0,
            quality_score=1.0,
            config_fingerprint=fingerprint,
        )
    repository.select_active_references(
        identity, MODEL_KEY, limit=10, quality_weight=0.75, diversity_weight=0.25
    )


def test_empty_catalog_reports_clean(tmp_path, demo_config):
    repository = SpeakerRepository(tmp_path / "speakers.db")
    search = _backend(SearchConfig(metric="cosine"))
    report = build_coherence_report(repository, search, demo_config, model_key=MODEL_KEY)
    assert report["status"] == "OK"
    assert report["catalogSize"] == 0
    assert set(report["checks"]) == set(ALL_CHECKS)
    assert report["issues"] == []


def test_config_mismatch_lists_speakers_and_matches_helper(tmp_path, demo_config):
    repository = SpeakerRepository(tmp_path / "speakers.db")
    base = np.array([1.0, 0.0], dtype=np.float32)
    _seed(repository, "MATCH", base, 2)
    _seed(repository, "OLD", base, 2, fingerprint="stale-fingerprint")

    fingerprint = current_extraction_fingerprint(demo_config)
    mismatched = mismatched_speaker_ids(repository, MODEL_KEY, fingerprint)
    assert mismatched == ["OLD"]

    report = build_coherence_report(
        repository, _backend(SearchConfig(metric="cosine")), demo_config, model_key=MODEL_KEY
    )
    config_check = report["checks"]["config"]
    assert config_check["count"] == 1
    assert config_check["speakerIds"] == ["OLD"]
    issues = [issue for issue in report["issues"] if issue["kind"] == "CONFIG_MISMATCH"]
    assert len(issues) == 1
    assert issues[0]["severity"] == "warn"
    assert issues[0]["speakerIds"] == ["OLD"]
    assert issues[0]["action"] == "re-enroll"
    assert report["status"] == "ISSUES"


def test_duplicate_check_raises_issue_with_cluster(tmp_path, demo_config):
    demo_config = updated(demo_config, enrollment={"aggregation": "multi_reference"})
    repository = SpeakerRepository(tmp_path / "speakers.db")
    same = np.array([1.0, 0.0], dtype=np.float32)
    other = np.array([0.0, 1.0], dtype=np.float32)
    _seed(repository, "DUP_A", same, 2)
    _seed(repository, "DUP_B", same, 1)
    _seed(repository, "SOLO", other, 1)

    search = _backend(SearchConfig(metric="cosine"))
    profiles = repository.list_profiles(MODEL_KEY)
    references = repository.list_references(MODEL_KEY)
    search.rebuild(profiles, references=references)

    report = build_coherence_report(
        repository, search, demo_config, model_key=MODEL_KEY, checks={"duplicates"}
    )
    duplicates = report["checks"]["duplicates"]
    assert duplicates["enabled"] is True
    assert duplicates["metric"] == "cosine"
    assert len(duplicates["autoMergeCandidates"]) == 1
    cluster_issues = [i for i in report["issues"] if i["kind"] == "DUPLICATE_CLUSTER"]
    assert len(cluster_issues) == 1
    assert set(cluster_issues[0]["speakerIds"]) == {"DUP_A", "DUP_B"}
    assert cluster_issues[0]["action"] == "merge"
    assert duplicates["suggestions"] == []


def test_duplicates_disabled_when_search_off(tmp_path, demo_config):
    demo_config = updated(demo_config, search={"enabled": False})
    repository = SpeakerRepository(tmp_path / "speakers.db")
    same = np.array([1.0, 0.0], dtype=np.float32)
    _seed(repository, "DUP_A", same, 2)
    _seed(repository, "DUP_B", same, 1)

    report = build_coherence_report(
        repository,
        _backend(SearchConfig(metric="cosine")),
        demo_config,
        model_key=MODEL_KEY,
        checks={"duplicates"},
    )
    duplicates = report["checks"]["duplicates"]
    assert duplicates["enabled"] is False
    assert duplicates["autoMergeCandidates"] == []
    assert report["issues"] == []


def test_thin_speakers_and_coverage(tmp_path, demo_config):
    repository = SpeakerRepository(tmp_path / "speakers.db")
    base = np.array([1.0, 0.0], dtype=np.float32)
    _seed(repository, "FULL", base, 3)
    _seed(repository, "SKINNY", base, 1)

    report = build_coherence_report(
        repository,
        _backend(SearchConfig(metric="cosine")),
        demo_config,
        model_key=MODEL_KEY,
        checks={"thinSpeakers", "coverage"},
        min_active_references=2,
    )
    thin = report["checks"]["thinSpeakers"]
    assert thin["minReferences"] == 2
    assert [item["speakerId"] for item in thin["speakers"]] == ["SKINNY"]
    thin_issue = [i for i in report["issues"] if i["kind"] == "THIN_SPEAKER"]
    assert thin_issue[0]["speakerIds"] == ["SKINNY"]
    assert thin_issue[0]["action"] == "re-enroll"
    coverage = report["checks"]["coverage"]
    assert coverage["perModelSpeakerCounts"].get(MODEL_KEY) == 2
    assert MODEL_KEY in coverage["perModelSpeakerCounts"]
    assert report["status"] == "ISSUES"


def test_unknown_check_is_rejected(tmp_path, demo_config):
    repository = SpeakerRepository(tmp_path / "speakers.db")
    with pytest.raises(ValueError, match="Unknown coherence"):
        build_coherence_report(
            repository,
            _backend(SearchConfig(metric="cosine")),
            demo_config,
            model_key=MODEL_KEY,
            checks={"nope"},
        )
