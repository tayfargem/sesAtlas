"""Unit tests for the enrolled-speaker detail page and the run record behind it.

Covers the additive schema migration, the provenance a reference now carries, the
enrollment run record and its stored settings, the two new endpoints, and the
page itself: what it shows, what it says when a recorded path no longer resolves,
and that the enroll screen's speaker link does not toggle its own checkbox.
"""

from __future__ import annotations

import shutil
import sqlite3
from pathlib import Path

import numpy as np
import soundfile as sf
from config_factory import updated
from fastapi.testclient import TestClient

from sa_app.api.app import create_app
from sa_speaker.enrollment.coherence import extraction_config_diff
from sa_speaker.persistence.database import SCHEMA, Database
from sa_speaker.persistence.speaker_repository import SpeakerRepository
from sa_speaker.types import EnrollmentSourceContext

SAMPLE_RATE = 16000


def _write_tone(path: Path, frequency: float = 180.0, duration: float = 2.0) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    time = np.arange(int(SAMPLE_RATE * duration), dtype=np.float32) / SAMPLE_RATE
    tone = (0.2 * np.sin(2 * np.pi * frequency * time)).astype(np.float32)
    sf.write(path, tone, SAMPLE_RATE)
    return path


def _reference(repository: SpeakerRepository, **overrides):
    payload = {
        "audio_sha256": "hash-1",
        "source_name": "call.wav",
        "recording_id": None,
        "channel_index": 0,
        "speech_duration_seconds": 12.5,
        "vad_activity_ratio": 0.8,
        "clipping_ratio": 0.0,
        "quality_score": 0.7,
    }
    payload.update(overrides)
    reference, _inserted = repository.add_reference(
        "ALICE",
        "Alice",
        "unit_test",
        np.ones(4, dtype=np.float32),
        **payload,
    )
    return reference


def test_migration_adds_provenance_columns_to_an_existing_database(tmp_path):
    """A database written by the previous schema gains the columns and keeps rows."""
    path = tmp_path / "legacy.sqlite"
    legacy = sqlite3.connect(path)
    legacy.executescript(
        """
        CREATE TABLE speakers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            external_id TEXT NOT NULL UNIQUE,
            display_name TEXT,
            active INTEGER NOT NULL DEFAULT 1,
            speaker_type TEXT NOT NULL DEFAULT 'HUMAN',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE speaker_references (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            speaker_id INTEGER NOT NULL REFERENCES speakers(id) ON DELETE CASCADE,
            model_key TEXT NOT NULL,
            dimension INTEGER NOT NULL,
            embedding BLOB NOT NULL,
            embedding_sha256 TEXT NOT NULL,
            audio_sha256 TEXT NOT NULL,
            source_name TEXT NOT NULL,
            recording_id TEXT,
            channel_index INTEGER NOT NULL DEFAULT 0,
            speech_duration_seconds REAL NOT NULL,
            vad_activity_ratio REAL NOT NULL,
            snr_db REAL NOT NULL DEFAULT 0,
            clipping_ratio REAL NOT NULL,
            quality_score REAL NOT NULL,
            active INTEGER NOT NULL DEFAULT 0,
            normalized INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        """
    )
    legacy.execute(
        "INSERT INTO speakers(external_id, display_name, created_at, updated_at)"
        " VALUES ('OLD', 'Old', '2020-01-01', '2020-01-01')"
    )
    legacy.commit()
    legacy.close()

    Database(path)
    repository = SpeakerRepository(path)
    row = repository.add_reference(
        "OLD",
        "Old",
        "unit_test",
        np.ones(4, dtype=np.float32),
        audio_sha256="hash",
        source_name="a.wav",
        recording_id=None,
        channel_index=0,
        speech_duration_seconds=1.0,
        vad_activity_ratio=1.0,
        clipping_ratio=0.0,
        quality_score=1.0,
    )[0]
    repository.close()

    assert row.source_relative_path is None
    # The pre-existing speaker survived the migration, and its reference row is
    # the one the new columns were added to rather than a re-created table.
    migrated = sqlite3.connect(path)
    assert migrated.execute("SELECT COUNT(*) FROM speakers").fetchone()[0] == 1
    assert migrated.execute("SELECT COUNT(*) FROM speaker_references").fetchone()[0] == 1
    assert "source_relative_path" in {
        item[1] for item in migrated.execute("PRAGMA table_info(speaker_references)")
    }
    assert (
        migrated.execute("SELECT value FROM metadata WHERE key='schema_version'").fetchone()[0]
        == "5"
    )
    migrated.close()


def test_reference_records_where_its_audio_came_from(tmp_path):
    repository = SpeakerRepository(tmp_path / "provenance.sqlite")

    from_source = _reference(
        repository,
        source_relative_path="03112223344/raw_wav_files/call.wav",
        data_source_id="source-1",
        data_source_name="Calls",
    )
    bare = _reference(repository, audio_sha256="hash-2", source_name="upload.wav")

    assert from_source.source_relative_path == "03112223344/raw_wav_files/call.wav"
    assert from_source.data_source_id == "source-1"
    assert from_source.data_source_name == "Calls"
    # A reference enrolled outside a registered source stores nulls rather than
    # an empty path the page would render as a broken link.
    assert bare.source_relative_path is None
    assert bare.data_source_id is None
    # Timestamps were always on the row; they are now readable.
    assert from_source.created_at is not None
    repository.close()


def test_source_context_reports_a_path_outside_its_root_as_unknown(tmp_path):
    root = tmp_path / "root"
    inside = root / "phone" / "call.wav"
    inside.parent.mkdir(parents=True)
    inside.write_bytes(b"x")
    outside = tmp_path / "other" / "call.wav"
    outside.parent.mkdir(parents=True)
    outside.write_bytes(b"x")
    context = EnrollmentSourceContext(root=root, data_source_id="s", data_source_name="n")

    assert context.relative_path(inside) == "phone/call.wav"
    # A path outside the root has no meaningful relative form; a chain of ".."
    # would be worse than saying nothing.
    assert context.relative_path(outside) is None


def test_run_record_keeps_settings_outcomes_and_skip_reasons(tmp_path):
    repository = SpeakerRepository(tmp_path / "runs.sqlite")
    recorder_stub = type("Stub", (), {"embedder": type("E", (), {"model_key": "unit_test"})()})()

    from sa_speaker.enrollment.run_recorder import EnrollmentRunRecorder

    recorder = EnrollmentRunRecorder(repository)
    run_id = recorder.begin(
        recorder_stub,
        source_kind="data_source",
        settings={"audio": {"target_sample_rate": 16000}},
        data_source_id="source-1",
        data_source_name="Calls",
    )
    recorder.record_speaker(
        run_id,
        "ALICE",
        status="ENROLLED",
        is_new=True,
        file_count=2,
        speech_duration_seconds=30.0,
        display_name="Alice",
    )
    recorder.record_warnings(
        run_id,
        "ALICE",
        [
            "short.wav: Audio duration 16.960s is below the minimum 111.000s",
            "clipped.wav: clipping ratio 0.2100 exceeds the limit — skipped",
        ],
    )
    recorder.finish(run_id, total_speakers=1, enrolled_count=1, failed_count=0)

    runs = repository.list_runs_for_speaker("ALICE")
    assert [run.id for run in runs] == [run_id]
    assert runs[0].settings == {"audio": {"target_sample_rate": 16000}}
    assert runs[0].data_source_name == "Calls"
    assert runs[0].enrolled_count == 1
    outcome = repository.list_run_outcome(run_id, "ALICE")
    assert outcome is not None and outcome.is_new is True
    # The warning text is split on its first colon into the file it names and the
    # reason, so the page can show them in their own columns.
    warnings = repository.list_run_warnings("ALICE")
    assert [item.source_name for item in warnings] == ["clipped.wav", "short.wav"]
    assert warnings[1].reason.startswith("Audio duration 16.960s")
    repository.close()


def test_extraction_config_diff_names_the_parameters_that_differ():
    diff = extraction_config_diff(
        {"window_seconds": 3.0, "vad_threshold": 0.5},
        {"window_seconds": 4.0, "vad_threshold": 0.5},
    )

    changed = [item for item in diff if not item["matches"]]
    assert [item["key"] for item in changed] == ["window_seconds"]
    assert changed[0]["stored"] == 3.0 and changed[0]["current"] == 4.0
    # A key stored but no longer configured is visible rather than ignored.
    removed = extraction_config_diff({"gone": 1}, {})
    assert [(item["key"], item["current"]) for item in removed] == [("gone", None)]
    assert extraction_config_diff(None, {"a": 1}) == []


def _enrolled_client(config, tmp_path: Path) -> TestClient:
    """A client whose catalog holds ``alice``, enrolled from a registered source.

    Aggregation is forced to ``multi_reference`` because the page's subject is the
    reference rows: in the demo fixture's ``centroid`` mode a speaker keeps a
    profile and no references at all, so there would be nothing to show.
    """
    settings = updated(config, enrollment={"aggregation": "multi_reference"})
    source_root = tmp_path / "recordings"
    _write_tone(source_root / "alice" / "sample.wav")
    client = TestClient(create_app(settings))
    added = client.post(
        "/v1/data-sources",
        json={"name": "Calls", "path": str(source_root), "sourceType": "folder"},
    )
    source_id = added.json()["source"]["id"]
    response = client.post(
        "/ui/enroll",
        data={"source_id": source_id, "selection": "all"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    # The id is returned with the client because ``/v1/data-sources`` lists the
    # active database first, so index 0 is not the source just enrolled.
    return client, source_id


def test_detail_page_shows_recordings_settings_and_runs(demo_config, tmp_path):
    client, _source_id = _enrolled_client(demo_config, tmp_path)
    try:
        page = client.get("/ui/speakers/alice")
        assert page.status_code == 200
        text = page.text
        # The recording is named, and the folder it came from is named too.
        assert "sample.wav" in text
        assert "alice/sample.wav" in text
        # The run that produced the speaker is recorded, not just the outcome.
        assert "Kayıt koşuları" in text
        # The settings table lists the extracted parameters it was enrolled with.
        assert "window_seconds" in text
        # The newest run's own settings are one disclosure away, with the run's
        # timestamp interpolated rather than the placeholder left in the text.
        # (The raw catalogue is also embedded in the page for app.js, so the
        # placeholder appears there by design and only the rendered label matters.)
        assert "Bu koşunun tam ayarları (2" in text
    finally:
        client.close()


def test_detail_page_reads_the_newest_reference_settings_not_only_the_profile(demo_config):
    """A speaker holding references but no profile still shows its stored settings.

    The page's contract is "the newest reference's settings, or the profile's when
    there are none" — the state a speaker lands in when a merge leaves reference
    rows without a matching profile. The settings were read through the serialized
    payload, which never carried them, so such a speaker wrongly said "no stored
    settings" instead of listing the reference's parameters.
    """
    with TestClient(create_app(demo_config)) as client:
        with client.app.state.service_state.lease() as runtime:
            runtime.repository.add_reference(
                "BOB",
                "Bob",
                runtime.embedder.model_key,
                np.ones(4, dtype=np.float32),
                audio_sha256="hash-bob",
                source_name="call.wav",
                recording_id=None,
                channel_index=0,
                speech_duration_seconds=3.0,
                vad_activity_ratio=0.9,
                clipping_ratio=0.0,
                quality_score=0.8,
                extraction_config={"window_seconds": 9.5},
            )
        page = client.get("/ui/speakers/BOB")
        assert page.status_code == 200
        # The settings table renders the reference's stored parameter rather
        # than the "no stored settings" note.
        assert "window_seconds" in page.text
        assert "9.5" in page.text


def test_detail_page_is_reachable_from_the_catalog_and_the_enroll_screen(demo_config, tmp_path):
    client, source_id = _enrolled_client(demo_config, tmp_path)
    try:
        catalog = client.get("/ui/catalog?speaker=alice")
        assert 'href="/ui/speakers/alice"' in catalog.text

        # The speaker table itself is the way in. The page used to be reachable
        # only from the inline reference card behind the name link, so a scan of
        # the catalog offered no route to a speaker's own record at all.
        assert 'href="/ui/speakers/alice"' in client.get("/ui/catalog").text
        # The live search swaps in the same table, so a filtered result offers
        # the same link rather than dropping back to the inline card.
        searched = client.get("/ui/catalog", params={"q": "alice", "speakersOnly": "1"})
        assert 'href="/ui/speakers/alice"' in searched.text

        enroll = client.get("/ui/enroll", params={"source": source_id})
        assert 'href="/ui/speakers/alice"' in enroll.text
        # The link sits outside the checkbox's label: a link nested inside a label
        # also activates the control the label wraps, so reading the record would
        # tick the speaker into the next run.
        before_link = enroll.text.split('href="/ui/speakers/alice"')[0]
        # Everything between the last closed label and the link is markup, not a
        # control: the anchor sits outside the label and cannot toggle the box.
        after_label = before_link.rsplit("</label>", 1)[-1]
        assert "<input" not in after_label
        assert "<label" not in after_label
    finally:
        client.close()


def test_detail_page_answers_404_for_an_unknown_speaker(demo_config):
    with TestClient(create_app(demo_config)) as client:
        assert client.get("/ui/speakers/nobody").status_code == 404


def test_detail_page_says_so_when_a_recorded_path_no_longer_exists(demo_config, tmp_path):
    """A recorded path is a snapshot; a moved file must not become a dead link."""
    client, _source_id = _enrolled_client(demo_config, tmp_path)
    try:
        (tmp_path / "recordings" / "alice" / "sample.wav").unlink()
        text = client.get("/ui/speakers/alice").text
        assert "dosya artık yok" in text
        # No link to the source analysis for a file that is no longer there; the
        # panel's own nav entry is the only source-analysis href on the page.
        assert "/ui/source-analysis?source=" not in text
    finally:
        client.close()


def test_detail_page_says_so_when_the_source_is_no_longer_registered(demo_config, tmp_path):
    """A removed source is reported as such, not as a missing file."""
    client, source_id = _enrolled_client(demo_config, tmp_path)
    try:
        shutil.rmtree(tmp_path / "recordings")
        assert client.delete(f"/v1/data-sources/{source_id}").status_code == 200
        text = client.get("/ui/speakers/alice").text
        assert "kaynak kaldırılmış" in text
        # The recorded path is still shown: it is the record of what was used.
        assert "alice/sample.wav" in text
    finally:
        client.close()


def test_detail_page_renders_an_inactive_speaker_with_a_notice(demo_config, tmp_path):
    client, _source_id = _enrolled_client(demo_config, tmp_path)
    try:
        client.post("/ui/catalog/speakers/alice/delete", follow_redirects=False)
        page = client.get("/ui/speakers/alice")
        assert page.status_code == 200
        assert "silinmiş olarak işaretli" in page.text
        # Restoring from the detail page returns to the detail page: an operator
        # who read one record should not be thrown back to the catalog.
        restored = client.post("/ui/catalog/speakers/alice/restore?from=1", follow_redirects=False)
        assert restored.headers["location"] == "/ui/speakers/alice?notice=restored"
    finally:
        client.close()


def test_endpoints_report_one_speaker_and_its_runs(demo_config, tmp_path):
    client, _source_id = _enrolled_client(demo_config, tmp_path)
    try:
        detail = client.get("/v1/speakers/alice")
        assert detail.status_code == 200
        payload = detail.json()
        assert payload["speaker"]["speakerId"] == "alice"
        assert payload["references"][0]["sourceRelativePath"] == "alice/sample.wav"
        assert payload["references"][0]["dataSourceId"]
        assert payload["references"][0]["createdAt"]
        assert "mismatch" in payload["settings"]
        assert payload["settings"]["diff"]

        runs = client.get("/v1/speakers/alice/runs")
        assert runs.status_code == 200
        assert runs.json()["runs"], "the enrollment run was not recorded"
        assert runs.json()["runs"][0]["sourceKind"] == "data_source"
        assert runs.json()["runs"][0]["status"] == "ENROLLED"

        assert client.get("/v1/speakers/nobody").status_code == 404
        assert client.get("/v1/speakers/nobody/runs").status_code == 404
    finally:
        client.close()


def test_schema_declares_the_run_tables():
    for table in ("enrollment_runs", "enrollment_run_speakers", "speaker_run_warnings"):
        assert f"CREATE TABLE IF NOT EXISTS {table}" in SCHEMA
