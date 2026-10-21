"""Data-source API wiring for folder layouts and GSM enrollment (offline demo stack)."""

import numpy as np
import soundfile as sf
from config_factory import updated
from fastapi.testclient import TestClient

from sa_app.api.app import create_app


def write_call(path, left_amplitude=0.8, right_amplitude=0.8, left_hz=190.0, right_hz=730.0):
    time = np.arange(8000, dtype=np.float32) / 16000
    left = left_amplitude * np.sin(2 * np.pi * left_hz * time)
    right = right_amplitude * np.sin(2 * np.pi * right_hz * time)
    sf.write(path, np.column_stack((left, right)).astype(np.float32), 16000)
    return path


def make_gsm_root(root, include_bad=True):
    phones = ("05550001122", "05559998877") if include_bad else ("05550001122",)
    for index, phone in enumerate(phones):
        directory = root / phone
        directory.mkdir(parents=True)
        if phone.endswith("8877"):
            # Crosstalk-only folder: identical channels on both sides.
            time = np.arange(8000, dtype=np.float32) / 16000
            tone = (0.4 * np.sin(2 * np.pi * 300.0 * time)).astype(np.float32)
            sf.write(directory / "call.wav", np.column_stack((tone, tone)), 16000)
        else:
            write_call(directory / f"call_{index}.wav")
    return root


def make_client(demo_config):
    return TestClient(create_app(demo_config))


def test_preview_auto_detects_gsm_layout_and_reports_phones(demo_config, tmp_path):
    root = make_gsm_root(tmp_path / "gsm", include_bad=False)
    demo_config = updated(demo_config, enrollment={"gsm_use_channel_sides": True})
    client = make_client(demo_config)

    response = client.get(
        "/v1/data-sources/preview-speakers", params={"path": str(root), "layout": "auto"}
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["layout"] == "gsm"
    assert payload["detection"]["gsmLikeSubfolders"] == 1
    good = payload["phones"][0]
    assert good["validCount"] == 1 and good["leftRole"] == "customer"
    speaker_ids = {item["speakerId"] for item in payload["speakers"]}
    assert speaker_ids == {
        "05550001122_left_customer",
        "05550001122_right_cc",
    }


def test_preview_gsm_layout_reports_crosstalk_warnings(demo_config, tmp_path):
    root = make_gsm_root(tmp_path / "gsm")
    demo_config = updated(demo_config, enrollment={"gsm_use_channel_sides": True})
    client = make_client(demo_config)

    response = client.get(
        "/v1/data-sources/preview-speakers",
        params={"path": str(root), "layout": "gsm"},
    )

    assert response.status_code == 200
    payload = response.json()
    bad = next(p for p in payload["phones"] if p["phone"] == "05559998877")
    assert bad["validCount"] == 0 and bad["crosstalkCount"] == 1
    assert any("05559998877" in warning for warning in payload["warnings"])


def test_preview_flat_layout_keeps_speaker_folders(demo_config, tmp_path):
    root = tmp_path / "speakers"
    (root / "ali").mkdir(parents=True)
    (root / "ali" / "a.wav").write_bytes(b"a")
    client = make_client(demo_config)

    response = client.get(
        "/v1/data-sources/preview-speakers",
        params={"path": str(root), "layout": "flat"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["layout"] == "flat"
    assert [item["speakerId"] for item in payload["speakers"]] == ["ali"]


def test_preview_owner_layout_keeps_speaker_folders(demo_config, tmp_path):
    root = tmp_path / "owners"
    (root / "ali" / "raw_wav_files").mkdir(parents=True)
    (root / "ali" / "raw_wav_files" / "a.wav").write_bytes(b"a")
    client = make_client(demo_config)

    response = client.get(
        "/v1/data-sources/preview-speakers",
        params={"path": str(root), "layout": "owner"},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["layout"] == "owner"
    assert [item["speakerId"] for item in payload["speakers"]] == ["ali"]


def _add_source_with_gsm_inventory(demo_config, tmp_path):
    """Register a GSM source with channel sides on; returns (source, ready config).

    The caller enrolls through a second client built from the derived config,
    so the channel-side setting reaches both the inventory and the run.
    """
    root = make_gsm_root(tmp_path / "gsm")
    ready = updated(demo_config, enrollment={"gsm_use_channel_sides": True})
    client = make_client(ready)

    added = client.post(
        "/v1/data-sources",
        json={"name": "Calls", "path": str(root), "sourceType": "folder", "folderLayout": "gsm"},
    )
    assert added.status_code == 200
    source = added.json()["source"]
    assert source["folderLayout"] == "gsm"
    assert source["stats"]["phoneCount"] == 2

    listed = client.get("/v1/data-sources").json()["sources"]
    stored = next(item for item in listed if item["id"] == source["id"])
    assert stored["folderLayout"] == "gsm"

    inventory = client.get(f"/v1/data-sources/{source['id']}/inventory").json()
    assert inventory["folderLayout"] == "gsm"
    assert len(inventory["phones"]) == 2
    assert any("05559998877" in warning for warning in inventory["warnings"])
    assert {item["speakerId"] for item in inventory["items"]} >= {
        "05550001122_left_customer",
        "05550001122_right_cc",
    }
    return source, ready


def test_enroll_from_gsm_source_enrolls_both_sides_of_selected_phone(demo_config, tmp_path):
    source, ready = _add_source_with_gsm_inventory(demo_config, tmp_path)
    client = make_client(ready)

    response = client.post(
        f"/v1/data-sources/{source['id']}/enroll",
        json={"selection": "selected", "speakerIds": ["05550001122"]},
    )

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "COMPLETED"
    assert payload["enrolledCount"] == 2
    assert {item["speakerId"] for item in payload["items"]} == {
        "05550001122_left_customer",
        "05550001122_right_cc",
    }


def test_patch_can_switch_flat_source_to_gsm_layout(demo_config, tmp_path):
    root = make_gsm_root(tmp_path / "calls")
    client = make_client(demo_config)
    added = client.post(
        "/v1/data-sources",
        json={"name": "Calls", "path": str(root), "sourceType": "folder"},
    )
    source_id = added.json()["source"]["id"]
    assert added.json()["source"]["folderLayout"] == "flat"

    patched = client.patch(f"/v1/data-sources/{source_id}", json={"folderLayout": "gsm"})

    assert patched.status_code == 200
    updated = patched.json()["source"]
    assert updated["folderLayout"] == "gsm"
    assert updated["stats"]["phoneCount"] == 2


def make_named_gsm_root(root, include_bad=True):
    good = root / "05550001122"
    good.mkdir(parents=True)
    write_call(good / "2026-01-01_10-00-00_gelen_1_1.wav")
    write_call(good / "2026-01-02_11-00-00_giden_2_2.wav")
    if include_bad:
        bad = root / "05559998877"
        bad.mkdir(parents=True)
        time = np.arange(8000, dtype=np.float32) / 16000
        tone = (0.4 * np.sin(2 * np.pi * 300.0 * time)).astype(np.float32)
        sf.write(bad / "2026-01-03_12-00-00_gelen_3_3.wav", tone, 16000)  # mono
    return root


def test_preview_gsm_named_default_extracts_only_customer(demo_config, tmp_path):
    root = make_named_gsm_root(tmp_path / "gsm", include_bad=True)
    client = make_client(demo_config)

    response = client.get(
        "/v1/data-sources/preview-speakers",
        params={"path": str(root), "layout": "gsm"},
    )

    assert response.status_code == 200
    payload = response.json()
    good = next(p for p in payload["phones"] if p["phone"] == "05550001122")
    assert good["gelenCount"] == 1 and good["gidenCount"] == 1
    assert good["extractedRoles"] == ["customer"]
    assert {item["speakerId"] for item in payload["speakers"]} == {"05550001122_customer"}
    bad = next(p for p in payload["phones"] if p["phone"] == "05559998877")
    assert bad["validCount"] == 0
    assert any("05559998877" in warning for warning in payload["warnings"])


def test_enroll_from_named_gsm_source_enrolls_customer_only(demo_config, tmp_path):
    root = make_named_gsm_root(tmp_path / "gsm", include_bad=False)
    client = make_client(demo_config)

    added = client.post(
        "/v1/data-sources",
        json={"name": "Calls", "path": str(root), "sourceType": "folder", "folderLayout": "gsm"},
    )
    source_id = added.json()["source"]["id"]

    response = client.post(f"/v1/data-sources/{source_id}/enroll", json={"selection": "all"})

    assert response.status_code == 200
    payload = response.json()
    assert payload["status"] == "COMPLETED"
    assert payload["enrolledCount"] == 1
    assert {item["speakerId"] for item in payload["items"]} == {"05550001122_customer"}


def test_enroll_from_flat_source_honors_saved_record_filters(demo_config, tmp_path, tone_factory):
    from sa_app.record_filters import RecordFilters

    root = tmp_path / "flat"
    (root / "ali").mkdir(parents=True)
    tone_factory("short.wav", 440.0, duration=0.2).replace(root / "ali" / "short.wav")
    tone_factory("long.wav", 440.0, duration=8.0).replace(root / "ali" / "long.wav")
    client = make_client(demo_config)
    added = client.post(
        "/v1/data-sources",
        json={"name": "Flat", "path": str(root), "sourceType": "folder", "folderLayout": "flat"},
    )
    source_id = added.json()["source"]["id"]

    # Without a quick set both recordings enroll for the single speaker.
    baseline = client.post(f"/v1/data-sources/{source_id}/enroll", json={"selection": "all"})
    assert baseline.status_code == 200
    assert baseline.json()["status"] == "COMPLETED"
    assert baseline.json()["enrolledCount"] == 1
    assert baseline.json()["items"][0]["fileCount"] == 2

    # A saved quick set replaces the base audio, so the short file is skipped.
    client.app.state.data_sources.set_record_filters(
        source_id, RecordFilters(minDurationSeconds=5.0)
    )

    filtered = client.post(f"/v1/data-sources/{source_id}/enroll", json={"selection": "all"})
    assert filtered.status_code == 200
    result = filtered.json()
    assert result["status"] == "COMPLETED"
    assert result["items"][0]["fileCount"] == 1
    assert any("short.wav" in warning for warning in result["items"][0]["warnings"])


def test_enroll_from_database_source_imports_profiles(demo_config, tmp_path, tone_factory):
    clip = tone_factory("database-source.wav", 220.0, duration=1.0)

    source_config = updated(
        demo_config,
        paths={"database": tmp_path / "source.db", "index": tmp_path / "source.faiss"},
    )
    with make_client(source_config) as source_client:
        enrolled = source_client.post(
            "/v1/enrollment",
            data={"speaker_id": "DB_001", "display_name": "Veritabanı Kaydı"},
            files=[("audio_files", (clip.name, clip.read_bytes(), "audio/wav"))],
        )
        assert enrolled.status_code == 200, enrolled.text

    active_config = updated(
        demo_config,
        paths={"database": tmp_path / "active.db", "index": tmp_path / "active.faiss"},
    )
    with make_client(active_config) as client:
        added = client.post(
            "/v1/data-sources",
            json={
                "name": "Kaynak DB",
                "path": str(source_config.paths.database),
                "sourceType": "database",
            },
        )
        assert added.status_code == 200, added.text
        source_id = added.json()["source"]["id"]

        inventory = client.get(f"/v1/data-sources/{source_id}/inventory").json()
        assert [item["speakerId"] for item in inventory["items"]] == ["DB_001"]

        imported = client.post(f"/v1/data-sources/{source_id}/enroll", json={"selection": "all"})
        assert imported.status_code == 200, imported.text
        assert imported.json()["status"] == "COMPLETED"
        assert imported.json()["items"] == [{"speakerId": "DB_001", "status": "ENROLLED"}]

        speakers = client.get("/v1/speakers").json()["speakers"]
        assert [item["externalId"] for item in speakers] == ["DB_001"]
        assert speakers[0]["models"][0]["profileCount"] == 1
