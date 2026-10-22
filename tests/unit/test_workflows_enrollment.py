from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

from sa_app.api.workflows import (
    _gsm_phone_names,
    _intra_job_workers,
    _selected_gsm_phones,
    analyze_data_source_file,
    enroll_data_source,
    safe_ui_result,
    source_audio_choices,
)
from sa_app.config.assembly import ApplicationConfig
from sa_speaker.types import BatchEnrollmentResult


def test_intra_job_workers():
    assert _intra_job_workers(None) == 1
    assert _intra_job_workers(MagicMock(intra_job_workers=4)) == 4
    assert _intra_job_workers(MagicMock(intra_job_workers=0)) == 1


def test_gsm_phone_resolution(tmp_path):
    p1 = tmp_path / "05551112233"
    p2 = tmp_path / "05559998877"
    p1.mkdir()
    p2.mkdir()
    (tmp_path / "not_a_dir.txt").write_text("file", encoding="utf-8")

    names = _gsm_phone_names(tmp_path)
    assert names == ["05551112233", "05559998877"]

    # Legacy selection
    legacy_sel = _selected_gsm_phones({"phoneNumbers": ["05551112233"]}, tmp_path)
    assert legacy_sel == {"05551112233"}

    # Selection dict
    sel_dict = _selected_gsm_phones(
        {"selection": "selected", "speakerIds": ["05559998877"]}, tmp_path
    )
    assert sel_dict == {"05559998877"}


def test_safe_ui_result():
    val = {"file": "/var/data/audio.wav", "score": 0.95}
    res = safe_ui_result(val, source_id="src1", relative_path="audio.wav")
    assert res["file"] == "audio.wav"
    assert "/v1/data-sources/src1/audio" in res["audioUrl"]


def test_enroll_data_source_owner_layout(tmp_path, monkeypatch):
    source_dir = tmp_path / "owner_data"
    source_dir.mkdir()

    registry = MagicMock()
    registry.get.return_value = {
        "id": "src1",
        "name": "Owner Source",
        "path": str(source_dir),
        "sourceType": "folder",
        "folderLayout": "owner",
    }
    registry.inventory.return_value = [{"speakerId": "owner1"}]
    registry.speaker_pattern.return_value = None

    mock_runtime = MagicMock()
    handle = MagicMock()
    config = ApplicationConfig()
    config = config.model_copy(
        update={"api": config.api.model_copy(update={"allowed_data_roots": [Path(tmp_path)]})}
    )

    batch_res = BatchEnrollmentResult(
        source=str(source_dir),
        status="COMPLETED",
        total_speakers=1,
        enrolled_count=1,
        failed_count=0,
        items=[],
    )
    monkeypatch.setattr("sa_app.api.workflows.enroll_owner_batch", lambda *a, **kw: batch_res)

    res = enroll_data_source(mock_runtime, registry, config, "src1", {}, handle)
    assert res["status"] == "COMPLETED"


def test_enroll_data_source_gsm_layout(tmp_path, monkeypatch):
    gsm_dir = tmp_path / "gsm_data"
    gsm_dir.mkdir()
    (gsm_dir / "05551112233").mkdir()

    registry = MagicMock()
    registry.get.return_value = {
        "id": "gsm_src",
        "name": "GSM Source",
        "path": str(gsm_dir),
        "sourceType": "folder",
        "folderLayout": "gsm",
    }

    mock_runtime = MagicMock()
    handle = MagicMock()
    config = ApplicationConfig()
    config = config.model_copy(
        update={"api": config.api.model_copy(update={"allowed_data_roots": [Path(tmp_path)]})}
    )

    from sa_speaker.enrollment import BatchEnrollmentEntry

    # Split mode
    monkeypatch.setattr(
        "sa_app.api.workflows.register_gsm_recordings_split", lambda *a, **kw: [{"id": "s1"}]
    )
    monkeypatch.setattr(
        "sa_app.api.workflows.gsm_inventory",
        lambda *a, **kw: ([{"phone": "05551112233"}], []),
    )
    res_split = enroll_data_source(
        mock_runtime, registry, config, "gsm_src", {"gsmMode": "split"}, handle
    )
    assert len(res_split) == 1

    # Roles mode
    batch_res = BatchEnrollmentResult(
        source=str(gsm_dir),
        status="COMPLETED",
        total_speakers=1,
        enrolled_count=1,
        failed_count=0,
        items=[],
    )
    monkeypatch.setattr(
        "sa_app.api.workflows.entries_from_gsm_directory",
        lambda *a, **kw: [
            BatchEnrollmentEntry(speaker_id="05551112233_cust", files=[Path("c.wav")])
        ],
    )
    monkeypatch.setattr("sa_app.api.workflows.enroll_batch", lambda *a, **kw: batch_res)
    res_roles = enroll_data_source(
        mock_runtime, registry, config, "gsm_src", {"gsmMode": "roles"}, handle
    )
    assert res_roles["status"] == "COMPLETED"


def test_analyze_data_source_file_and_choices(tmp_path, monkeypatch):
    audio = tmp_path / "sample.wav"
    audio.write_bytes(b"dummy")

    source = {
        "id": "s1",
        "path": str(tmp_path),
        "sourceType": "folder",
    }
    registry = MagicMock()
    registry.get.return_value = source
    registry.resolve_relative_path.return_value = audio

    monkeypatch.setattr(
        "sa_app.api.workflows.folder_inventory",
        lambda *a, **kw: [{"speakerId": "s1", "files": ["sample.wav"]}],
    )
    choices, total = source_audio_choices(registry, "s1")
    assert any(c["relativePath"] == "sample.wav" for c in choices)
    assert total >= 1

    config = ApplicationConfig()
    config = config.model_copy(
        update={"api": config.api.model_copy(update={"allowed_data_roots": [Path(tmp_path)]})}
    )

    services = MagicMock()
    registry.resolve_audio.return_value = audio
    monkeypatch.setattr(
        "sa_app.api.workflows.create_inference_executor",
        lambda cfg, services: MagicMock(
            run=lambda req, config: {"segments": [{"start": 0.0, "end": 1.0}]}
        ),
    )

    out = analyze_data_source_file(
        services, registry, config, "s1", "sample.wav", operation="process"
    )
    assert "segments" in out
    assert len(out["segments"]) == 1
