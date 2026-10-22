from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pytest

from sa_app.cli.main import (
    _extract_dotted_overrides,
    _parse_scales,
    main,
)
from sa_speaker.types import (
    BatchEnrollmentResult,
    ProcessingResult,
    SpeakerResult,
    StageTiming,
    VerificationResult,
)


def test_extract_dotted_overrides():
    filtered, dotted = _extract_dotted_overrides(["--app.mode=benchmark", "--config", "cfg.yaml"])
    assert dotted == ["app.mode=benchmark"]
    assert filtered == ["--config", "cfg.yaml"]

    filtered2, dotted2 = _extract_dotted_overrides(["--app.mode", "benchmark", "enroll"])
    assert dotted2 == ["app.mode=benchmark"]
    assert filtered2 == ["enroll"]

    # Missing value
    with pytest.raises(SystemExit, match="requires a value"):
        _extract_dotted_overrides(["--app.mode"])

    with pytest.raises(SystemExit, match="requires a value"):
        _extract_dotted_overrides(["--app.mode", "--next-flag"])


def test_parse_scales():
    assert _parse_scales("1,10,50") == [1, 10, 50]
    with pytest.raises(SystemExit, match="non-empty"):
        _parse_scales("")
    with pytest.raises(SystemExit, match="non-empty"):
        _parse_scales(None)


def test_cli_enroll(monkeypatch, demo_config, tmp_path):
    mock_runtime = MagicMock()
    mock_runtime.enrollment.enroll.return_value = {"speakerId": "spk1", "enrolled": True}
    monkeypatch.setattr("sa_app.cli.main.create_services", lambda cfg: mock_runtime)

    audio = tmp_path / "test.wav"
    audio.write_bytes(b"dummy")

    exit_code = main(["enroll", "--speaker-id", "spk1", "--display-name", "Speaker 1", str(audio)])
    assert exit_code == 0
    mock_runtime.enrollment.enroll.assert_called_once_with("spk1", [str(audio)], "Speaker 1")


def test_cli_enroll_batch_options(monkeypatch, demo_config, tmp_path):
    mock_runtime = MagicMock()
    monkeypatch.setattr("sa_app.cli.main.create_services", lambda cfg: mock_runtime)

    # Missing --identity-mapping with --recordings-manifest
    with pytest.raises(SystemExit, match="requires --identity-mapping"):
        main(["enroll-batch", "--recordings-manifest", "recs.csv"])

    # Directory source success
    batch_dir = tmp_path / "speakers"
    batch_dir.mkdir()
    report = BatchEnrollmentResult(
        source=str(batch_dir),
        status="COMPLETED",
        total_speakers=1,
        enrolled_count=1,
        failed_count=0,
        items=[],
        total_files=2,
    )
    monkeypatch.setattr(
        "sa_app.cli.main.entries_from_directory", lambda d, f: [("s1", Path("a.wav"))]
    )
    monkeypatch.setattr("sa_app.cli.main.enroll_batch", lambda enr, entries, src: report)

    out_file = tmp_path / "report.json"
    code = main(["enroll-batch", "--directory", str(batch_dir), "--output", str(out_file)])
    assert code == 0
    assert out_file.is_file()

    # When report has failures, returncode is 2
    failed_report = BatchEnrollmentResult(
        source=str(batch_dir),
        status="FAILED",
        total_speakers=1,
        enrolled_count=0,
        failed_count=1,
        items=[],
        total_files=2,
    )
    monkeypatch.setattr("sa_app.cli.main.enroll_batch", lambda enr, entries, src: failed_report)
    code = main(["enroll-batch", "--directory", str(batch_dir), "--output", str(out_file)])
    assert code == 2


def test_cli_register_recording(monkeypatch, tmp_path):
    mock_runtime = MagicMock()
    monkeypatch.setattr("sa_app.cli.main.create_services", lambda cfg: mock_runtime)

    # Directory with no audio files prints warning
    empty_dir = tmp_path / "empty_dir"
    empty_dir.mkdir()
    out = tmp_path / "reg.json"
    main(["register-recording", str(empty_dir), "--output", str(out)])
    assert out.is_file()

    # Directory with audio files
    audio_dir = tmp_path / "audio_dir"
    audio_dir.mkdir()
    f1 = audio_dir / "f1.wav"
    f1.write_bytes(b"dummy")
    monkeypatch.setattr("sa_app.cli.main.iter_audio_files", lambda d: [f1])
    mock_runtime.enrollment.enroll_recording.return_value = {"recordingId": "f1"}
    main(["register-recording", str(audio_dir), "--output", str(out)])
    mock_runtime.enrollment.rebuild_search_index.assert_called()

    # Single file
    f2 = tmp_path / "f2.wav"
    f2.write_bytes(b"dummy")
    main(
        [
            "register-recording",
            "--recording-id",
            "rec99",
            "--display-name",
            "Call 99",
            str(f2),
            "--output",
            str(out),
        ]
    )


def test_cli_gsm_commands(monkeypatch, tmp_path):
    mock_runtime = MagicMock()
    monkeypatch.setattr("sa_app.cli.main.create_services", lambda cfg: mock_runtime)

    gsm_dir = tmp_path / "gsm"
    gsm_dir.mkdir()
    out_csv = tmp_path / "gsm.csv"
    out_json = tmp_path / "gsm.json"

    # analyze-gsm
    fake_report = MagicMock()
    monkeypatch.setattr("sa_app.cli.main.analyze_named_gsm_folder", lambda d: fake_report)
    monkeypatch.setattr("sa_app.cli.main.analyze_gsm_folder", lambda *args, **kwargs: fake_report)
    monkeypatch.setattr("sa_app.cli.main.write_gsm_csv_report", lambda rep, out: Path(out))
    monkeypatch.setattr("sa_app.cli.main.serialize_gsm_report", lambda rep: {"status": "ok"})

    code = main(["analyze-gsm", "--directory", str(gsm_dir), "--output", str(out_csv)])
    assert code == 0

    code = main(
        [
            "analyze-gsm",
            "--directory",
            str(gsm_dir),
            "--use-channel-sides",
            "--output",
            str(out_csv),
        ]
    )
    assert code == 0

    # enroll-gsm split
    monkeypatch.setattr(
        "sa_app.cli.main.register_gsm_recordings_split", lambda d, enr: [{"id": "split1"}]
    )
    code = main(["enroll-gsm", "--directory", str(gsm_dir), "--split", "--output", str(out_json)])
    assert code == 0

    # enroll-gsm roles
    report = BatchEnrollmentResult(
        source=str(gsm_dir),
        status="COMPLETED",
        total_speakers=1,
        enrolled_count=1,
        failed_count=0,
        items=[],
        total_files=1,
    )
    monkeypatch.setattr(
        "sa_app.cli.main.entries_from_gsm_directory",
        lambda *args, **kwargs: [("cust", Path("c.wav"))],
    )
    monkeypatch.setattr("sa_app.cli.main.enroll_batch", lambda enr, entries, src: report)
    code = main(
        [
            "enroll-gsm",
            "--directory",
            str(gsm_dir),
            "--extract-roles",
            "customer,cc",
            "--output",
            str(out_json),
        ]
    )
    assert code == 0


def test_cli_pipeline_commands(monkeypatch, tmp_path):
    mock_runtime = MagicMock()
    monkeypatch.setattr("sa_app.cli.main.create_services", lambda cfg: mock_runtime)
    audio = tmp_path / "test.wav"
    audio.write_bytes(b"dummy")

    # identify single speaker
    spk1 = SpeakerResult(
        speaker_label="speaker_0",
        identity="spk1",
        decision="MATCH",
        similarity=0.9,
        speech_duration_seconds=1.0,
    )
    mock_runtime.pipeline.process.return_value = ProcessingResult(
        file=str(audio),
        sample_rate=16000,
        channel_mode="mono",
        vad_enabled=True,
        diarization_enabled=False,
        embedding_model="fake",
        search_backend="numpy",
        speakers=[spk1],
        timing=StageTiming(),
    )
    assert main(["identify", str(audio)]) == 0

    # identify multiple speakers error
    mock_runtime.pipeline.process.return_value = ProcessingResult(
        file=str(audio),
        sample_rate=16000,
        channel_mode="mono",
        vad_enabled=True,
        diarization_enabled=False,
        embedding_model="fake",
        search_backend="numpy",
        speakers=[spk1, spk1],
        timing=StageTiming(),
    )
    with pytest.raises(SystemExit, match="identify requires one speaker"):
        main(["identify", str(audio)])

    # verify
    mock_runtime.pipeline.verify.return_value = VerificationResult(
        speaker_id="spk1",
        decision="MATCH",
        similarity=0.9,
        threshold=0.7,
    )
    assert main(["verify", "--speaker-id", "spk1", str(audio)]) == 0

    # diarize
    mock_runtime.pipeline.diarize.return_value = []
    assert main(["diarize", str(audio)]) == 0

    # process with and without emotion
    mock_runtime.emotion = MagicMock()
    mock_runtime.emotion.analyze_audio.return_value = None
    assert main(["process", str(audio)]) == 0

    mock_runtime.emotion = None
    assert main(["process", str(audio)]) == 0

    # emotion when emotion is disabled
    with pytest.raises(SystemExit, match="Emotion analysis is disabled"):
        main(["emotion", str(audio)])

    mock_runtime.emotion = MagicMock()
    mock_runtime.emotion.analyze_audio.return_value = {"emotion": "happy"}
    assert main(["emotion", str(audio)]) == 0

    # embed
    mock_runtime.pipeline.embed_file.return_value = np.zeros(192, dtype=np.float32)
    mock_runtime.embedder.model_key = "fake_embedder"
    out_npy = tmp_path / "emb.npy"
    assert main(["embed", str(audio), "--output", str(out_npy)]) == 0
    assert out_npy.is_file()

    # rebuild-index
    mock_runtime.repository.list_profiles.return_value = ["s1"]
    mock_runtime.repository.list_references.return_value = ["s1_ref"]
    assert main(["rebuild-index"]) == 0


def test_cli_benchmark_commands(monkeypatch, tmp_path):
    mock_runtime = MagicMock()
    monkeypatch.setattr("sa_app.cli.main.create_services", lambda cfg: mock_runtime)

    manifest = tmp_path / "bench.csv"
    manifest.write_text("dummy\n", encoding="utf-8")
    enr_manifest = tmp_path / "enr.csv"
    enr_manifest.write_text("dummy\n", encoding="utf-8")
    out_json = tmp_path / "bench.json"
    out_csv = tmp_path / "bench.csv"

    # compare_models with enrollment-manifest
    monkeypatch.setattr(
        "sa_app.cli.main.compare_models",
        lambda cfg, enr, man: {"models": [{"model": "m1", "eer": 0.05}]},
    )
    code = main(
        [
            "benchmark",
            "--manifest",
            str(manifest),
            "--enrollment-manifest",
            str(enr_manifest),
            "--output",
            str(out_json),
            "--csv-output",
            str(out_csv),
        ]
    )
    assert code == 0
    assert out_json.is_file()
    assert out_csv.is_file()

    # scaling benchmark
    monkeypatch.setattr(
        "sa_app.cli.main.run_scaling_benchmark",
        lambda rt, man, scales: {"scales": [{"scale": 1, "eer": 0.05}]},
    )
    code = main(
        [
            "benchmark",
            "--manifest",
            str(manifest),
            "--scales",
            "1,10",
            "--output",
            str(out_json),
            "--csv-output",
            str(out_csv),
        ]
    )
    assert code == 0

    # ser-benchmark disabled error vs success
    mock_runtime.emotion = None
    with pytest.raises(SystemExit, match="Emotion analysis is disabled"):
        main(["ser-benchmark", "--manifest", str(manifest)])

    mock_runtime.emotion = MagicMock()
    monkeypatch.setattr(
        "sa_app.cli.main.run_emotion_benchmark", lambda em, cfg, man: {"status": "ok"}
    )
    code = main(["ser-benchmark", "--manifest", str(manifest), "--output", str(out_json)])
    assert code == 0
