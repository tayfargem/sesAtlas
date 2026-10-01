"""The catalog page's duplicate cross-check and its merge actions.

The detection and merge logic itself is covered by the unit suites; what these
tests pin down is that the operator surface offers it: the on-demand check runs,
its findings render, and each merge button actually absorbs the speaker.
"""

from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from sa_app.api.app import create_app


@pytest.fixture
def duplicated_catalog(demo_config, tone_factory):
    """Two speakers enrolled from the same audio plus an unrelated third."""
    demo_config.enrollment.aggregation = "multi_reference"
    demo_config.enrollment.min_total_speech_seconds = 0.1
    app = create_app(demo_config)

    with TestClient(app) as client:
        for speaker_id, wav in (
            ("DUP_A", tone_factory("dup-a.wav", 300, duration=1.0)),
            ("DUP_B", tone_factory("dup-b.wav", 300, duration=1.0)),
            ("SOLO", tone_factory("other.wav", 990, duration=1.0)),
        ):
            response = client.post(
                "/v1/enrollment",
                data={"speaker_id": speaker_id, "display_name": f"Name {speaker_id}"},
                files=[("audio_files", (wav.name, wav.read_bytes(), "audio/wav"))],
            )
            assert response.status_code == 200, response.text
        yield client


def _duplicates_card(page: str) -> str:
    card = re.search(r'<section id="duplicates".*?</section>', page, re.S)
    assert card, "the catalog page has no duplicates card"
    return card.group(0)


def _speaker_ids(client) -> set[str]:
    return {item["externalId"] for item in client.get("/v1/speakers").json()["speakers"]}


def test_the_duplicate_check_runs_only_when_asked(demo_config) -> None:
    """The cross-check queries every speaker against the catalog, so it is opt-in."""
    with TestClient(create_app(demo_config)) as client:
        default = client.get("/ui/catalog")
        assert default.status_code == 200
        card = _duplicates_card(default.text)
        assert "Yinelenen kayıtlar" in card
        assert 'href="/ui/catalog?duplicates=1"' in card, "no way to ask for the check"
        assert "Denetim henüz çalıştırılmadı." in card

        checked = client.get("/ui/catalog?duplicates=1")
        assert checked.status_code == 200
        card = _duplicates_card(checked.text)
        assert "Birbirine benzeyen iki farklı konuşmacı bulunamadı." in card


def test_the_report_lists_the_cluster_with_names_and_scores(duplicated_catalog) -> None:
    card = _duplicates_card(duplicated_catalog.get("/ui/catalog?duplicates=1").text)

    assert "Name DUP_A" in card and "Name DUP_B" in card
    assert 'name="canonical_id" value="DUP_A"' in card
    assert 'name="member_ids" value="DUP_B"' in card
    assert "Name SOLO" not in card
    assert 'action="/ui/catalog/duplicates/auto-merge"' in card
    # The score is the raw similarity the thresholds are expressed in, not a gauge.
    assert "0.9" in card or "1.0" in card, "the pair similarity is not shown"


def test_merging_a_cluster_absorbs_its_members(duplicated_catalog) -> None:
    merged = duplicated_catalog.post(
        "/ui/catalog/duplicates/merge-cluster",
        data={"canonical_id": "DUP_A", "member_ids": ["DUP_A", "DUP_B"]},
        follow_redirects=False,
    )

    assert merged.status_code == 303
    assert merged.headers["location"] == "/ui/catalog?duplicates=1&notice=merged"
    assert _speaker_ids(duplicated_catalog) == {"DUP_A", "SOLO"}
    references = duplicated_catalog.get("/v1/speakers/DUP_A/references").json()["references"]
    assert len(references) == 1, "identical audio should be dropped, not copied"


def test_merging_one_side_of_a_suggestion_pair(duplicated_catalog) -> None:
    """A below-threshold pair is advisory: the operator picks the direction."""
    merged = duplicated_catalog.post(
        "/ui/catalog/duplicates/merge-pair",
        data={"canonical_id": "DUP_B", "duplicate_id": "DUP_A"},
        follow_redirects=False,
    )

    assert merged.status_code == 303
    assert _speaker_ids(duplicated_catalog) == {"DUP_B", "SOLO"}


def test_auto_merge_clears_every_cluster(duplicated_catalog) -> None:
    merged = duplicated_catalog.post(
        "/ui/catalog/duplicates/auto-merge", data={}, follow_redirects=False
    )

    assert merged.status_code == 303
    remaining = duplicated_catalog.get("/v1/speakers/duplicates").json()
    assert not remaining["autoMergeCandidates"]
    assert _speaker_ids(duplicated_catalog) == {"DUP_A", "SOLO"}


def test_merge_is_refused_when_the_two_speakers_are_the_same(duplicated_catalog) -> None:
    response = duplicated_catalog.post(
        "/ui/catalog/duplicates/merge-pair",
        data={"canonical_id": "DUP_A", "duplicate_id": "DUP_A"},
    )

    assert response.status_code == 422
    assert "kendisiyle birleştirilemez" in response.text


def test_merge_reports_an_unknown_speaker(duplicated_catalog) -> None:
    response = duplicated_catalog.post(
        "/ui/catalog/duplicates/merge-pair",
        data={"canonical_id": "DUP_A", "duplicate_id": "NOPE"},
    )

    assert response.status_code == 404


def test_merging_is_refused_when_detection_is_disabled(demo_config, tone_factory) -> None:
    demo_config.speaker_management.dedup_enabled = False
    demo_config.enrollment.aggregation = "multi_reference"
    demo_config.enrollment.min_total_speech_seconds = 0.1
    with TestClient(create_app(demo_config)) as client:
        wav = tone_factory("only.wav", 300, duration=1.0)
        client.post(
            "/v1/enrollment",
            data={"speaker_id": "ONLY"},
            files=[("audio_files", (wav.name, wav.read_bytes(), "audio/wav"))],
        )

        card = _duplicates_card(client.get("/ui/catalog?duplicates=1").text)
        assert "devre dışı" in card

        for path in ("auto-merge", "merge-cluster"):
            response = client.post(
                f"/ui/catalog/duplicates/{path}",
                data={"canonical_id": "ONLY", "member_ids": ["ONLY"]},
            )
            assert response.status_code == 409, path
