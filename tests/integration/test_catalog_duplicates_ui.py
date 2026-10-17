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
from sa_app.config.assembly import overlay_config


@pytest.fixture
def duplicated_catalog(demo_config, tone_factory):
    """Two speakers enrolled from the same audio plus an unrelated third."""
    demo_config = overlay_config(
        demo_config, enrollment={"aggregation": "multi_reference", "min_total_speech_seconds": 0.1}
    )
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
    assert 'name="pair"' not in card.split("<tbody>")[0], "the header carries no match"


def test_the_score_filter_starts_from_the_duplicate_threshold(duplicated_catalog) -> None:
    """Auto = the threshold the detector itself calls safe, so strong rows start ticked."""
    card = _duplicates_card(duplicated_catalog.get("/ui/catalog?duplicates=1").text)

    assert 'name="minScore"' in card
    assert 'value="0.95"' in card, "auto is not the duplicate threshold"
    assert re.search(r'name="pair" value="DUP_A\|DUP_B"[^>]*checked', card), (
        "an auto-mergeable match starts unticked"
    )


def test_the_default_filter_hides_weaker_matches_until_the_bar_is_lowered(
    demo_config, tone_factory
) -> None:
    """Auto shows only what the detector would auto-merge; suggestions need a lower bar.

    The filter removes rows rather than merely unticking them, which is what makes
    select-all mean "everything I am looking at".
    """
    demo_config = overlay_config(
        demo_config,
        speaker_management={"suggestion_score_threshold": 0.1},
        enrollment={"aggregation": "multi_reference", "min_total_speech_seconds": 0.1},
    )
    with TestClient(create_app(demo_config)) as client:
        for speaker_id, frequency in (("A", 300), ("C", 990)):
            wav = tone_factory(f"{speaker_id}.wav", frequency, duration=1.0)
            response = client.post(
                "/v1/enrollment",
                data={"speaker_id": speaker_id},
                files=[("audio_files", (wav.name, wav.read_bytes(), "audio/wav"))],
            )
            assert response.status_code == 200, response.text

        report = client.get("/v1/speakers/duplicates").json()
        advisory = [
            pair
            for pair in report["suggestions"]
            if {pair["sourceId"], pair["targetId"]} == {"A", "C"}
        ]
        assert advisory, "the fixture no longer produces an advisory pair to filter"
        assert advisory[0]["score"] < report["duplicateThreshold"]

        auto = _duplicates_card(client.get("/ui/catalog?duplicates=1").text)
        assert 'name="pair" value="A|C"' not in auto, (
            "a below-threshold suggestion is listed at the default filter"
        )
        assert "Bu benzerlik değerinin üzerinde eşleşme yok." in auto
        # Nothing to select, so the bulk tools and the merge form are not offered.
        assert "data-duplicate-select" not in auto
        assert 'id="duplicate-merge-form"' not in auto

        lowered = _duplicates_card(client.get("/ui/catalog?duplicates=1&minScore=0").text)
        assert 'name="pair" value="A|C"' in lowered, "a lower bar does not reveal the pair"
        assert re.search(r'name="pair" value="A\|C"[^>]*checked', lowered), (
            "a revealed match is not pre-selected"
        )


def test_matching_rows_appear_while_weaker_ones_stay_filtered(demo_config, tone_factory) -> None:
    """A mixed catalog shows the strong pair and counts the one it is holding back."""
    demo_config = overlay_config(
        demo_config,
        speaker_management={"suggestion_score_threshold": 0.1},
        enrollment={"aggregation": "multi_reference", "min_total_speech_seconds": 0.1},
    )
    with TestClient(create_app(demo_config)) as client:
        for speaker_id, frequency in (("A", 300), ("B", 300), ("C", 990)):
            wav = tone_factory(f"{speaker_id}.wav", frequency, duration=1.0)
            response = client.post(
                "/v1/enrollment",
                data={"speaker_id": speaker_id},
                files=[("audio_files", (wav.name, wav.read_bytes(), "audio/wav"))],
            )
            assert response.status_code == 200, response.text

        card = _duplicates_card(client.get("/ui/catalog?duplicates=1").text)
        assert 'name="pair" value="A|B"' in card, "the cluster is missing at its own threshold"
        assert 'name="pair" value="A|C"' not in card
        assert "eşleşmenin" in card or "Showing" in card, "the held-back rows are not counted"


def test_the_score_filter_is_clamped_and_survives_a_bad_value(duplicated_catalog) -> None:
    for raw, expected in (("5", "1.0"), ("-2", "0.0"), ("nonsense", "0.95")):
        card = _duplicates_card(
            duplicated_catalog.get(f"/ui/catalog?duplicates=1&minScore={raw}").text
        )
        assert f'value="{expected}"' in card, raw


def test_select_all_and_deselect_all_are_offered(duplicated_catalog) -> None:
    card = _duplicates_card(duplicated_catalog.get("/ui/catalog?duplicates=1").text)

    assert 'data-duplicate-select="all"' in card
    assert 'data-duplicate-select="none"' in card
    # They must not be inside the merge form: a filter or a bulk toggle is not part
    # of the merge payload, and HTML forbids a nested form for the filter.
    assert card.count("<form") == card.count("</form>")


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
    demo_config = overlay_config(
        demo_config, enrollment={"aggregation": "multi_reference", "min_total_speech_seconds": 0.1}
    )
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


def test_linked_reference_audio_is_playable(
    monkeypatch, tmp_path, demo_config, tone_factory
) -> None:
    """References play from their original library file, seeking to their range."""
    monkeypatch.chdir(tmp_path)
    dataset = tmp_path / "linked-dataset"
    for speaker_id in ("A", "B"):
        (dataset / speaker_id).mkdir(parents=True)
        tone_factory(f"{speaker_id}.wav", 300, duration=1.0).replace(
            dataset / speaker_id / "call.wav"
        )
    demo_config = overlay_config(
        demo_config, enrollment={"aggregation": "multi_reference", "min_total_speech_seconds": 0.1}
    )
    with TestClient(create_app(demo_config)) as client:
        added = client.post(
            "/v1/data-sources",
            json={"name": "Linked", "path": str(dataset), "sourceType": "folder"},
        ).json()["source"]
        for speaker_id in ("A", "B"):
            enrolled = client.post(
                f"/v1/data-sources/{added['id']}/enroll",
                json={"selection": "selected", "speakerIds": [speaker_id]},
            )
            assert enrolled.status_code == 200, enrolled.text

        card = _duplicates_card(client.get("/ui/catalog?duplicates=1").text)
        buttons = re.findall(r'data-speaker-play[^>]*data-audio-src="([^"]+)"', card)
        assert len(buttons) == 2, "both sides of the match need a player"
        assert all(src.startswith(f"/v1/data-sources/{added['id']}/audio?") for src in buttons)
        # The button seeks to the reference's recorded speech range.
        assert 'data-seek="0.0"' in card and 'data-end="' in card
        assert "audio_missing" not in card

        played = client.get(buttons[0])
        assert played.status_code == 200, played.text
        assert played.headers["content-type"] == "audio/wav"
        assert played.content[:4] == b"RIFF", "the player is not serving the reference audio"
        assert played.headers["accept-ranges"] == "bytes"


def test_linked_reference_playback_seeks_the_cropped_window(
    monkeypatch, tmp_path, demo_config, tone_factory
) -> None:
    """A tail analysis window crops the head; play buttons seek the true file position.

    A 2 s recording analyzed in its last 1 s has its speech at stream [0, 1),
    which is file [1, 2): the button must seek to 1.0, not 0.0, so playback
    lands where the speech actually is in the original library file.
    """
    monkeypatch.chdir(tmp_path)
    dataset = tmp_path / "cropped-dataset"
    for speaker_id in ("A", "B"):
        (dataset / speaker_id).mkdir(parents=True)
        tone_factory(f"{speaker_id}.wav", 300, duration=2.0).replace(
            dataset / speaker_id / "call.wav"
        )
    demo_config = overlay_config(
        demo_config,
        audio={"analysis_window_origin": "tail", "analysis_window_seconds": 1.0},
        enrollment={"aggregation": "multi_reference", "min_total_speech_seconds": 0.1},
    )
    with TestClient(create_app(demo_config)) as client:
        added = client.post(
            "/v1/data-sources",
            json={"name": "Cropped", "path": str(dataset), "sourceType": "folder"},
        ).json()["source"]
        for speaker_id in ("A", "B"):
            enrolled = client.post(
                f"/v1/data-sources/{added['id']}/enroll",
                json={"selection": "selected", "speakerIds": [speaker_id]},
            )
            assert enrolled.status_code == 200, enrolled.text

        card = _duplicates_card(client.get("/ui/catalog?duplicates=1").text)
        buttons = re.findall(r'data-speaker-play[^>]*data-audio-src="([^"]+)"', card)
        assert len(buttons) == 2, "both sides of the match need a player"
        # The crop offset is folded into the recorded range: the reference's
        # speech is the second half of the original file.
        seeks = re.findall(r'data-seek="([^"]+)"', card)
        assert seeks == ["1.0", "1.0"]
        assert 'data-end="2.0"' in card


def test_audio_without_a_linked_source_is_stated_rather_than_offered(
    demo_config, tone_factory
) -> None:
    """An upload leaves no file to link, so the row must say so."""
    demo_config = overlay_config(
        demo_config, enrollment={"aggregation": "multi_reference", "min_total_speech_seconds": 0.1}
    )
    with TestClient(create_app(demo_config)) as client:
        for speaker_id in ("A", "B"):
            wav = tone_factory(f"{speaker_id}.wav", 300, duration=1.0)
            client.post(
                "/v1/enrollment",
                data={"speaker_id": speaker_id},
                files=[("audio_files", (wav.name, wav.read_bytes(), "audio/wav"))],
            )

        card = _duplicates_card(client.get("/ui/catalog?duplicates=1").text)
        assert "data-speaker-play" not in card
        assert "bağlı kayıt yok" in card


def test_merged_speakers_references_still_play(
    monkeypatch, tmp_path, demo_config, tone_factory
) -> None:
    """A merge re-points references to the survivor; they must keep playing."""
    monkeypatch.chdir(tmp_path)
    dataset = tmp_path / "merge-dataset"
    # Different tones, so the two references are distinct audio and the merge
    # keeps both; the pair is posted directly, as a ticked row would.
    for speaker_id, frequency in (("A", 300), ("B", 320)):
        (dataset / speaker_id).mkdir(parents=True)
        tone_factory(f"{speaker_id}.wav", frequency, duration=1.0).replace(
            dataset / speaker_id / "call.wav"
        )
    demo_config = overlay_config(
        demo_config, enrollment={"aggregation": "multi_reference", "min_total_speech_seconds": 0.1}
    )
    with TestClient(create_app(demo_config)) as client:
        added = client.post(
            "/v1/data-sources",
            json={"name": "Merge", "path": str(dataset), "sourceType": "folder"},
        ).json()["source"]
        for speaker_id in ("A", "B"):
            enrolled = client.post(
                f"/v1/data-sources/{added['id']}/enroll",
                json={"selection": "selected", "speakerIds": [speaker_id]},
            )
            assert enrolled.status_code == 200, enrolled.text

        merged = client.post(
            "/ui/catalog/duplicates/merge-selected",
            data={"pair": ["A|B"]},
            follow_redirects=False,
        )
        assert merged.status_code == 303

        detail = client.get("/ui/speakers/A")
        assert detail.status_code == 200
        players = re.findall(r'data-speaker-play[^>]*data-audio-src="([^"]+)"', detail.text)
        # The survivor holds both speakers' references, and every one resolves.
        assert len(players) >= 2, "the merged speaker lost its playable references"
        for src in players:
            played = client.get(src)
            assert played.status_code == 200, played.text
            assert played.content[:4] == b"RIFF"


def test_auto_merge_clears_every_cluster(duplicated_catalog) -> None:
    merged = duplicated_catalog.post(
        "/ui/catalog/duplicates/auto-merge", data={}, follow_redirects=False
    )

    assert merged.status_code == 303
    remaining = duplicated_catalog.get("/v1/speakers/duplicates").json()
    assert not remaining["autoMergeCandidates"]
    assert _speaker_ids(duplicated_catalog) == {"DUP_A", "SOLO"}


def test_merging_is_refused_when_detection_is_disabled(demo_config, tone_factory) -> None:
    demo_config = overlay_config(
        demo_config,
        speaker_management={"dedup_enabled": False},
        enrollment={"aggregation": "multi_reference", "min_total_speech_seconds": 0.1},
    )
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
