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


def test_the_report_lists_each_match_compactly_with_a_checkbox(duplicated_catalog) -> None:
    card = _duplicates_card(duplicated_catalog.get("/ui/catalog?duplicates=1").text)

    assert "Name DUP_A" in card and "Name DUP_B" in card
    assert "Name SOLO" not in card, "an unrelated speaker is listed as a match"
    assert 'name="pair" value="DUP_A|DUP_B"' in card
    assert 'action="/ui/catalog/duplicates/merge-selected"' in card
    assert 'action="/ui/catalog/duplicates/auto-merge"' in card
    # The score is the raw similarity the thresholds are expressed in, not a gauge.
    assert "0.9" in card or "1.0" in card, "the pair similarity is not shown"
    # One row per similarity edge, whatever threshold produced it.
    rows = re.findall(r'name="pair" value="([^"]+)"', card)
    assert rows == ["DUP_A|DUP_B"]
    assert 'name="pair"' not in card.split('<tbody>')[0], "the header carries no match"


def test_merging_the_selected_match_absorbs_the_other_speaker(duplicated_catalog) -> None:
    merged = duplicated_catalog.post(
        "/ui/catalog/duplicates/merge-selected",
        data={"pair": ["DUP_A|DUP_B"]},
        follow_redirects=False,
    )

    assert merged.status_code == 303
    assert merged.headers["location"] == "/ui/catalog?duplicates=1&notice=merged"
    assert _speaker_ids(duplicated_catalog) == {"DUP_A", "SOLO"}
    references = duplicated_catalog.get("/v1/speakers/DUP_A/references").json()["references"]
    assert len(references) == 1, "identical audio should be dropped, not copied"


def test_overlapping_selected_matches_merge_as_one_group(demo_config, tone_factory) -> None:
    """A~B and B~C are one component; merging them separately would delete B twice."""
    demo_config.enrollment.aggregation = "multi_reference"
    demo_config.enrollment.min_total_speech_seconds = 0.1
    with TestClient(create_app(demo_config)) as client:
        for speaker_id in ("A", "B", "C"):
            wav = tone_factory(f"{speaker_id}.wav", 300, duration=1.0)
            response = client.post(
                "/v1/enrollment",
                data={"speaker_id": speaker_id},
                files=[("audio_files", (wav.name, wav.read_bytes(), "audio/wav"))],
            )
            assert response.status_code == 200, response.text

        merged = client.post(
            "/ui/catalog/duplicates/merge-selected",
            data={"pair": ["A|B", "B|C"]},
            follow_redirects=False,
        )

        assert merged.status_code == 303
        # All three tie on references, so the lexicographic rule keeps "A"; the point
        # is that one component collapsed to one speaker instead of two conflicting
        # merges where the second would fail on the already-deleted id.
        assert _speaker_ids(client) == {"A"}
        references = client.get("/v1/speakers/A/references").json()["references"]
        assert len(references) == 1, "identical audio is dropped, not stacked"


def test_merging_nothing_selected_is_refused(duplicated_catalog) -> None:
    response = duplicated_catalog.post("/ui/catalog/duplicates/merge-selected", data={})

    assert response.status_code == 422
    assert "en az bir eşleşme" in response.text


def test_merging_an_unknown_speaker_is_refused(duplicated_catalog) -> None:
    response = duplicated_catalog.post(
        "/ui/catalog/duplicates/merge-selected", data={"pair": ["DUP_A|NOPE"]}
    )

    assert response.status_code == 404
    assert "NOPE" in response.text


def test_retained_reference_audio_is_playable(demo_config, tone_factory) -> None:
    """The retained enrolment store is what lets an operator judge a match by ear."""
    demo_config.enrollment.store_reference_audio = True
    demo_config.enrollment.aggregation = "multi_reference"
    demo_config.enrollment.min_total_speech_seconds = 0.1
    with TestClient(create_app(demo_config)) as client:
        for speaker_id in ("A", "B"):
            wav = tone_factory(f"{speaker_id}.wav", 300, duration=1.0)
            response = client.post(
                "/v1/enrollment",
                data={"speaker_id": speaker_id},
                files=[("audio_files", (wav.name, wav.read_bytes(), "audio/wav"))],
            )
            assert response.status_code == 200, response.text

        card = _duplicates_card(client.get("/ui/catalog?duplicates=1").text)
        sources = re.findall(
            r'<audio class="audio-preview duplicate-player"[^>]*src="([^"]+)"', card
        )
        assert len(sources) == 2, "both sides of the match need a player"
        assert "audio_missing" not in card

        played = client.get(sources[0])
        assert played.status_code == 200, played.text
        assert played.headers["content-type"] == "audio/wav"
        assert played.content[:4] == b"RIFF", "the player is not serving the retained audio"
        assert played.headers["accept-ranges"] == "bytes"


def test_a_missing_recording_is_refused(demo_config, tone_factory) -> None:
    demo_config.enrollment.store_reference_audio = True
    with TestClient(create_app(demo_config)) as client:
        wav = tone_factory("only.wav", 300, duration=1.0)
        client.post(
            "/v1/enrollment",
            data={"speaker_id": "ONLY"},
            files=[("audio_files", (wav.name, wav.read_bytes(), "audio/wav"))],
        )
        assert client.get("/ui/catalog/speakers/ONLY/reference-audio/nope.wav").status_code == 404
        # A name may not climb out of the speaker's own folder.
        escape = client.get("/ui/catalog/speakers/ONLY/reference-audio/..%2Fdb.sqlite3")
        assert escape.status_code == 404


def test_audio_not_retained_is_stated_rather_than_offered(demo_config, tone_factory) -> None:
    """Without the store there is nothing to play, so the row must say so."""
    demo_config.enrollment.aggregation = "multi_reference"
    demo_config.enrollment.min_total_speech_seconds = 0.1
    with TestClient(create_app(demo_config)) as client:
        for speaker_id in ("A", "B"):
            wav = tone_factory(f"{speaker_id}.wav", 300, duration=1.0)
            client.post(
                "/v1/enrollment",
                data={"speaker_id": speaker_id},
                files=[("audio_files", (wav.name, wav.read_bytes(), "audio/wav"))],
            )

        card = _duplicates_card(client.get("/ui/catalog?duplicates=1").text)
        assert "<audio" not in card
        assert "ses kaydedilmemiş" in card


def test_absorbed_speakers_audio_is_no_longer_reachable(demo_config, tone_factory) -> None:
    """A merge deletes the row; its orphaned audio must stop being servable."""
    demo_config.enrollment.store_reference_audio = True
    demo_config.enrollment.aggregation = "multi_reference"
    demo_config.enrollment.min_total_speech_seconds = 0.1
    with TestClient(create_app(demo_config)) as client:
        for speaker_id in ("A", "B"):
            wav = tone_factory(f"{speaker_id}.wav", 300, duration=1.0)
            client.post(
                "/v1/enrollment",
                data={"speaker_id": speaker_id},
                files=[("audio_files", (wav.name, wav.read_bytes(), "audio/wav"))],
            )
        card = _duplicates_card(client.get("/ui/catalog?duplicates=1").text)
        players = dict(
            (match.group(2), match.group(1))
            for match in re.finditer(
                r'src="(/ui/catalog/speakers/([^/"]+)/reference-audio/[^"]+)"', card
            )
        )
        assert set(players) == {"A", "B"}, players

        merged = client.post(
            "/ui/catalog/duplicates/merge-selected",
            data={"pair": ["A|B"]},
            follow_redirects=False,
        )
        assert merged.status_code == 303

        absorbed = players["B"]
        assert client.get(absorbed).status_code == 404, "the absorbed speaker still plays"
        assert client.get(players["A"]).status_code == 200, "the surviving speaker still plays"


def test_auto_merge_clears_every_cluster(duplicated_catalog) -> None:
    merged = duplicated_catalog.post(
        "/ui/catalog/duplicates/auto-merge", data={}, follow_redirects=False
    )

    assert merged.status_code == 303
    remaining = duplicated_catalog.get("/v1/speakers/duplicates").json()
    assert not remaining["autoMergeCandidates"]
    assert _speaker_ids(duplicated_catalog) == {"DUP_A", "SOLO"}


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

        for path in ("auto-merge", "merge-selected"):
            response = client.post(
                f"/ui/catalog/duplicates/{path}",
                data={"pair": ["ONLY|NOPE"]},
            )
            assert response.status_code == 409, path
