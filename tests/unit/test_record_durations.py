"""Record duration in the lists that show records.

Durations come from two places and the tests pin each down: a stored total read
from the database (a speaker's enrolled speech), and a header probe of the audio
file itself (a source's files). The probe is memoised per request, and an
unreadable file must read as unknown rather than as zero seconds.
"""

from __future__ import annotations

import numpy as np
import pytest
import soundfile as sf
from fastapi.testclient import TestClient

from sa_app.api.app import create_app
from sa_app.api.workflows import source_audio_choices
from sa_app.audio_duration import DurationProbe
from sa_app.data_source_analysis import collect_recording_measures, list_subfolders
from sa_app.data_sources import DataSourceRegistry, folder_inventory


@pytest.fixture
def audio_tree(tmp_path):
    """A folder source with two identities of known length, and one broken file."""
    root = tmp_path / "recordings"
    sample_rate = 16000
    for speaker, seconds in (("alice", 2.0), ("bob", 3.0)):
        folder = root / speaker
        folder.mkdir(parents=True)
        time = np.arange(int(sample_rate * seconds), dtype=np.float32) / sample_rate
        tone = (0.3 * np.sin(2 * np.pi * 220 * time)).astype(np.float32)
        sf.write(folder / "clip.wav", tone, sample_rate)
    (root / "alice" / "broken.wav").write_bytes(b"not audio at all")
    return root


def test_the_probe_reports_a_length_and_survives_an_unreadable_file(audio_tree) -> None:
    probe = DurationProbe()

    assert probe.duration(audio_tree / "alice" / "clip.wav") == pytest.approx(2.0, abs=0.01)
    assert probe.duration(audio_tree / "alice" / "broken.wav") is None
    assert probe.duration(audio_tree / "missing.wav") is None


def test_the_probe_reads_each_file_once(audio_tree, monkeypatch) -> None:
    """A page that walks a tree twice must not pay for two header reads per file."""
    probe = DurationProbe()
    path = audio_tree / "alice" / "clip.wav"
    reads: list[str] = []
    original = sf.info

    def counting(target):
        reads.append(str(target))
        return original(target)

    monkeypatch.setattr(sf, "info", counting)
    first = probe.duration(path)
    second = probe.duration(path)

    assert len(reads) == 1, "the second lookup was not served from the memo"
    assert first == second


def test_a_total_reports_the_unreadable_count_separately(audio_tree) -> None:
    total, unreadable = DurationProbe().total(
        [audio_tree / "alice" / "clip.wav", audio_tree / "alice" / "broken.wav"]
    )

    assert total == pytest.approx(2.0, abs=0.01)
    assert unreadable == 1, "a short total must not be reported as complete"


def test_inventory_carries_a_duration_only_when_probed(audio_tree) -> None:
    without = folder_inventory(audio_tree)
    assert all("durationSeconds" not in item for item in without), (
        "an unprobed inventory must keep its previous shape"
    )

    with_probe = folder_inventory(audio_tree, probe=DurationProbe())
    durations = {item["speakerId"]: item["durationSeconds"] for item in with_probe}
    assert durations["alice"] == pytest.approx(2.0, abs=0.01)
    assert durations["bob"] == pytest.approx(3.0, abs=0.01)


def test_the_scan_and_the_subfolder_list_share_one_probe(audio_tree) -> None:
    probe = DurationProbe()
    measures = collect_recording_measures(audio_tree, probe=probe)
    subfolders = list_subfolders(audio_tree, probe=probe)

    by_name = {folder.name: folder for folder in subfolders}
    assert measures.file_count == 3, "the broken file still counts as a file"
    assert measures.unreadable_files == 1
    assert by_name["alice"].duration_seconds == pytest.approx(2.0, abs=0.01)
    assert by_name["alice"].file_count == 2


def test_subfolders_without_a_probe_report_no_duration(audio_tree) -> None:
    assert all(folder.duration_seconds is None for folder in list_subfolders(audio_tree))


def test_the_picker_shows_a_duration_for_each_offered_file(audio_tree) -> None:
    registry = DataSourceRegistry(audio_tree.parent / "sources.db")
    registry.add("recordings", audio_tree, "folder")

    without, _total = source_audio_choices(registry, registry.list()[0]["id"])
    assert all(choice["durationSeconds"] is None for choice in without)

    source_id = registry.list()[0]["id"]
    with_probe, total = source_audio_choices(registry, source_id, probe=DurationProbe())
    assert total == 3
    by_name = {choice["fileName"]: choice["durationSeconds"] for choice in with_probe}
    assert by_name["clip.wav"] in (pytest.approx(2.0, abs=0.01), pytest.approx(3.0, abs=0.01))
    assert by_name["broken.wav"] is None


def _enroll(client, tmp_path, speaker_id: str, seconds: float) -> None:
    sample_rate = 16000
    time = np.arange(int(sample_rate * seconds), dtype=np.float32) / sample_rate
    tone = (0.3 * np.sin(2 * np.pi * 220 * time)).astype(np.float32)
    path = tmp_path / f"{speaker_id}.wav"
    sf.write(path, tone, sample_rate)
    response = client.post(
        "/v1/enrollment",
        data={"speaker_id": speaker_id},
        files=[("audio_files", (path.name, path.read_bytes(), "audio/wav"))],
    )
    assert response.status_code == 200, response.text


def test_the_catalog_speaker_table_shows_the_stored_speech_total(demo_config, tmp_path) -> None:
    with TestClient(create_app(demo_config)) as client:
        _enroll(client, tmp_path, "ALICE", 2.0)
        with client.app.state.service_state.lease() as runtime:
            stored = runtime.repository.speech_duration_by_speaker()["ALICE"]
        page = client.get("/ui/catalog").text

    assert "Süre" in page, "the speaker table has no duration column"
    # The column must show exactly what the catalog stored, formatted by the
    # duration filter (whole seconds plus a locale unit).
    rendered = f"<td>{stored:.0f} sn</td>"
    assert rendered in page, f"expected {rendered!r} in the speaker row"


def test_the_result_rows_show_the_speech_duration(demo_config) -> None:
    """Duration was already on the result payload and simply was not rendered."""
    with TestClient(create_app(demo_config)) as client:
        client.app.state.job_store.save(
            "match-result",
            "-",
            "analyze",
            {
                "jobId": "match-result",
                "kind": "analyze",
                "state": "completed",
                "phase": "done",
                "total": 1,
                "done": 1,
                "elapsedSeconds": 12.5,
                "result": {
                    "speakers": [
                        {
                            "speakerLabel": "Konuşmacı 1",
                            "identity": "ALICE",
                            "metric": "cosine",
                            "decision": "ACCEPTED",
                            "similarity": 0.91,
                            "speechDurationSeconds": 7.0,
                            "candidates": [{"speakerId": "ALICE", "similarity": 0.91}],
                        }
                    ]
                },
            },
        )
        page = client.get("/ui/jobs?job=match-result").text

    assert "<td>7 sn</td>" in page, "the result row does not show its duration"
    assert "Geçen süre" in page, "the job list has no elapsed column"
