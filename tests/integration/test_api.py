import numpy as np
import pytest
from fastapi.testclient import TestClient

from sa_app.api.app import create_app
from sa_app.config.assembly import overlay_config
from sa_stt import STTResult, TranscriptionService, TranscriptSegment
from sa_tts import SynthesisResult, SynthesisService, TurkishTTSEngine


class StubSTTEngine:
    def transcribe(self, audio, *, return_timestamps=True):
        assert return_timestamps is True
        assert audio.is_file()
        return STTResult(
            text="Deneme metni.",
            segments=[TranscriptSegment(0.0, 0.5, "Deneme metni.")],
            processing_time_seconds=0.01,
            model_name="stub-tr",
        )


class StubTTSEngine(TurkishTTSEngine):
    def synthesize(self, text, destination):
        destination.write_bytes(b"RIFFstub")
        return SynthesisResult(
            text=text,
            normalized_text=text.lower(),
            model_name="cloud0day3/antalia-mini",
            model_revision="stub-rev",
            variant="fp32",
            sample_rate=48000,
            duration_seconds=0.5,
            processing_time_seconds=0.01,
            seed=1,
            steps=8,
            cfg=2.0,
            speed=0.95,
        )


def test_health_ready_and_routes(demo_config, tone_factory):
    path = tone_factory("a.wav", 300)
    app = create_app(demo_config)
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/ready").status_code == 200
        files = [("audio_files", ("a.wav", path.read_bytes(), "audio/wav"))]
        response = client.post("/v1/enrollment", data={"speaker_id": "A"}, files=files)
        assert response.status_code == 200, response.text
        assert response.json()["status"] == "ENROLLED"
        assert response.json()["referenceCount"] == 1
        assert response.json()["speechDurationSeconds"] == 0.5
        response = client.post(
            "/v1/identify",
            data={"metric": "hybrid"},
            files={"audio_file": ("a.wav", path.read_bytes(), "audio/wav")},
        )
        assert response.status_code == 200, response.text
        assert response.json()["identity"] == "A"
        assert response.json()["metric"] == "hybrid"
        assert response.json()["candidatePoolSize"] == 1
        assert "referenceEvidence" in response.json()
        response = client.post(
            "/v1/identify",
            data={"all_metrics": "true"},
            files={"audio_file": ("a.wav", path.read_bytes(), "audio/wav")},
        )
        assert response.status_code == 200, response.text
        metric_results = response.json()["results"]
        assert [item["metric"] for item in metric_results] == [
            "hybrid",
            "cosine",
            "l2",
            "hamming",
        ]
        assert all(item["identity"] == "A" for item in metric_results)
        assert client.get("/v1/speakers").json()["speakers"][0]["externalId"] == "A"
        response = client.post(
            "/v1/process",
            files={"audio_file": ("a.wav", path.read_bytes(), "audio/wav")},
        )
        assert response.status_code == 200
        assert response.json()["processing"]["embeddingModel"] == "fake_deterministic"
        assert response.json()["emotion"]["emotionModel"] == "fake_emotion_deterministic"


def test_enrollment_hard_filtering_skips_short_records_with_warnings(demo_config, tone_factory):
    demo_config = overlay_config(
        demo_config,
        enrollment={
            "hard_filtering": True,
            "hard_filter_min_seconds": 1.0,
            "hard_filter_tail_seconds": 1.0,
        },
    )
    app = create_app(demo_config)
    with TestClient(app) as client:
        short = tone_factory("short.wav", 300, duration=0.5)
        long = tone_factory("long.wav", 440, duration=3.0)
        files = [
            ("audio_files", (short.name, short.read_bytes(), "audio/wav")),
            ("audio_files", (long.name, long.read_bytes(), "audio/wav")),
        ]
        response = client.post("/v1/enrollment", data={"speaker_id": "A"}, files=files)
        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["status"] == "ENROLLED"
        assert payload["referenceCount"] == 1
        assert payload["speechDurationSeconds"] == pytest.approx(1.0)
        assert any("below the minimum" in warning for warning in payload["warnings"]), payload[
            "warnings"
        ]


def test_enrollment_recording_registers_diarized_personas(demo_config, tone_factory):
    demo_config = overlay_config(
        demo_config,
        diarization={"enabled": True, "provider": "fake"},
        enrollment={
            "register_recordings_split": True,
            "registration_split_analysis": "full",
            "registration_min_persona_speech_seconds": 0.1,
            "min_reference_speech_seconds": 0.1,
        },
    )
    app = create_app(demo_config)
    with TestClient(app) as client:
        recording = tone_factory("544111.wav", 300, duration=6.0)
        response = client.post(
            "/v1/enrollment/recording",
            data={"recording_id": "544111"},
            files={"audio_file": ("544111.wav", recording.read_bytes(), "audio/wav")},
        )
        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["recordingId"] == "544111"
        assert payload["splitApplied"] is True
        assert payload["detectedSpeakerCount"] == 2
        assert [item["speakerId"] for item in payload["personas"]] == [
            "544111_s1",
            "544111_s2",
        ]
        assert all(item["status"] == "ENROLLED" for item in payload["personas"])
        speaker_ids = {item["externalId"] for item in client.get("/v1/speakers").json()["speakers"]}
        assert {"544111_s1", "544111_s2"} <= speaker_ids
        # re-running the same recording reuses the same persona ids
        again = client.post(
            "/v1/enrollment/recording",
            data={"recording_id": "544111"},
            files={"audio_file": ("544111b.wav", recording.read_bytes(), "audio/wav")},
        )
        assert again.status_code == 200, again.text
        assert [item["speakerId"] for item in again.json()["personas"]] == [
            "544111_s1",
            "544111_s2",
        ]


def test_enrollment_recording_without_split_uses_plain_id(demo_config, tone_factory):
    demo_config = overlay_config(
        demo_config,
        diarization={"enabled": True, "provider": "fake"},
        enrollment={
            "register_recordings_split": False,
            "registration_min_persona_speech_seconds": 0.1,
            "min_reference_speech_seconds": 0.1,
        },
    )
    app = create_app(demo_config)
    with TestClient(app) as client:
        recording = tone_factory("plain.wav", 300, duration=6.0)
        response = client.post(
            "/v1/enrollment/recording",
            data={"recording_id": "PLAIN"},
            files={"audio_file": ("plain.wav", recording.read_bytes(), "audio/wav")},
        )
        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["splitApplied"] is False
        assert [item["speakerId"] for item in payload["personas"]] == ["PLAIN"]


def test_speaker_duplicates_detect_and_auto_merge(demo_config, tone_factory):
    demo_config = overlay_config(
        demo_config, enrollment={"aggregation": "multi_reference", "min_total_speech_seconds": 0.1}
    )
    app = create_app(demo_config)

    def enroll(speaker_id: str, wav) -> None:
        response = client.post(
            "/v1/enrollment",
            data={"speaker_id": speaker_id, "display_name": speaker_id},
            files=[("audio_files", (wav.name, wav.read_bytes(), "audio/wav"))],
        )
        assert response.status_code == 200, response.text

    with TestClient(app) as client:
        same_a = tone_factory("dup-a.wav", 300, duration=1.0)
        same_b = tone_factory("dup-b.wav", 300, duration=1.0)
        other = tone_factory("other.wav", 990, duration=1.0)
        enroll("DUP_A", same_a)
        enroll("DUP_B", same_b)
        enroll("SOLO", other)

        detected = client.get("/v1/speakers/duplicates")
        assert detected.status_code == 200, detected.text
        payload = detected.json()
        assert payload["enabled"] is True
        assert payload["catalogSize"] == 3
        assert payload["metric"] == "cosine"  # auto -> search.metric
        assert len(payload["autoMergeCandidates"]) == 1
        cluster = payload["autoMergeCandidates"][0]
        assert cluster["memberIds"] == ["DUP_A", "DUP_B"]
        assert cluster["canonicalId"] == "DUP_A"  # tied references -> lexicographic
        assert cluster["componentScore"] >= 0.95
        assert cluster["scores"][0]["score"] >= 0.95

        merged = client.post("/v1/speakers/duplicates/auto-merge", json={})
        assert merged.status_code == 200, merged.text
        merged_body = merged.json()
        assert merged_body["status"] == "MERGED"
        assert merged_body["clusterCount"] == 1
        merged_cluster = merged_body["mergedClusters"][0]
        assert merged_cluster["canonicalId"] == "DUP_A"
        assert merged_cluster["mergedIds"] == ["DUP_B"]
        # identical enrollment audio is de-duplicated, not duplicated, on merge
        assert merged_cluster["droppedDuplicateCount"] == 1

        active = client.get("/v1/speakers").json()["speakers"]
        assert {item["externalId"] for item in active} == {"DUP_A", "SOLO"}
        remaining_refs = client.get("/v1/speakers/DUP_A/references").json()["references"]
        assert len(remaining_refs) == 1
        assert not client.get("/v1/speakers/duplicates").json()["autoMergeCandidates"]

        filtered = client.post(
            "/v1/speakers/duplicates/auto-merge", json={"canonicalIds": ["NOPE"]}
        )
        assert filtered.status_code == 200, filtered.text
        assert filtered.json()["status"] == "NO_DUPLICATES"


def test_speaker_duplicates_disabled_when_dedup_toggled_off(demo_config, tone_factory):
    demo_config = overlay_config(demo_config, speaker_management={"dedup_enabled": False})
    app = create_app(demo_config)
    with TestClient(app) as client:
        payload = client.get("/v1/speakers/duplicates").json()
        assert payload["enabled"] is False
        assert payload["autoMergeCandidates"] == []
        assert payload["suggestions"] == []
        assert client.post("/v1/speakers/duplicates/auto-merge", json={}).status_code == 503


def test_coherence_report_is_shared_across_checks(demo_config, tone_factory):
    demo_config = overlay_config(
        demo_config, enrollment={"aggregation": "multi_reference", "min_total_speech_seconds": 0.1}
    )
    app = create_app(demo_config)
    with TestClient(app) as client:
        same = tone_factory("coh-a.wav", 300, duration=1.0)
        other = tone_factory("coh-b.wav", 990, duration=1.0)
        for speaker_id, wav in (("A", same), ("B", other)):
            response = client.post(
                "/v1/enrollment",
                data={"speaker_id": speaker_id, "display_name": speaker_id},
                files=[("audio_files", (wav.name, wav.read_bytes(), "audio/wav"))],
            )
            assert response.status_code == 200, response.text

        report = client.get("/v1/coherence")
        assert report.status_code == 200, report.text
        payload = report.json()
        assert payload["catalogSize"] == 2
        assert set(payload["checks"]) == {"config", "duplicates", "thinSpeakers", "coverage"}

        config_check = payload["checks"]["config"]
        assert config_check["count"] == 0
        assert config_check["speakerIds"] == []
        assert payload["checks"]["duplicates"]["enabled"] is True
        assert payload["checks"]["duplicates"]["catalogSize"] == 2
        assert payload["checks"]["coverage"]["perModelSpeakerCounts"]
        assert "thinSpeakers" in payload["checks"]

        # subset selection keeps an expensive search check out of the response
        cheap = client.get("/v1/coherence?checks=config,coverage").json()
        assert set(cheap["checks"]) == {"config", "coverage"}
        assert "duplicates" not in cheap["checks"]

        bad = client.get("/v1/coherence?checks=not-a-check")
        assert bad.status_code == 422

    # /v1/speakers/config-status reuses the shared fingerprint helpers
    with TestClient(create_app(demo_config)) as fresh:
        status = fresh.get("/v1/speakers/config-status")
        assert status.status_code == 200
        body = status.json()
        assert body["mismatchedSpeakerCount"] == 0
        assert body["mismatchedSpeakerIds"] == []


def test_coherence_duplicates_issue_after_merge_action(demo_config, tone_factory):
    demo_config = overlay_config(
        demo_config, enrollment={"aggregation": "multi_reference", "min_total_speech_seconds": 0.1}
    )
    app = create_app(demo_config)
    with TestClient(app) as client:
        same_a = tone_factory("coh-dup-a.wav", 300, duration=1.0)
        same_b = tone_factory("coh-dup-b.wav", 300, duration=1.0)
        for speaker_id, wav in (("DUP_1", same_a), ("DUP_2", same_b)):
            response = client.post(
                "/v1/enrollment",
                data={"speaker_id": speaker_id, "display_name": speaker_id},
                files=[("audio_files", (wav.name, wav.read_bytes(), "audio/wav"))],
            )
            assert response.status_code == 200, response.text

        payload = client.get("/v1/coherence?checks=duplicates").json()
        cluster = [i for i in payload["issues"] if i["kind"] == "DUPLICATE_CLUSTER"]
        assert len(cluster) == 1
        assert set(cluster[0]["speakerIds"]) == {"DUP_1", "DUP_2"}
        assert cluster[0]["action"] == "merge"
        assert payload["status"] == "ISSUES"


def test_speaker_catalog_rename_delete_restore_and_references(demo_config, tone_factory):
    demo_config = overlay_config(demo_config, enrollment={"aggregation": "multi_reference"})
    first = tone_factory("cat-a1.wav", 300)
    second = tone_factory("cat-a2.wav", 420)
    app = create_app(demo_config)

    with TestClient(app) as client:
        for wav in (first, second):
            enrolled = client.post(
                "/v1/enrollment",
                data={"speaker_id": "CAT_A", "display_name": "Katalog Kişisi"},
                files=[("audio_files", (wav.name, wav.read_bytes(), "audio/wav"))],
            )
            assert enrolled.status_code == 200, enrolled.text

        references = client.get("/v1/speakers/CAT_A/references").json()["references"]
        assert len(references) == 2

        renamed = client.patch("/v1/speakers/CAT_A", json={"displayName": "Yeni Ad"})
        assert renamed.status_code == 200, renamed.text
        assert renamed.json()["speaker"]["displayName"] == "Yeni Ad"
        assert client.get("/v1/speakers").json()["speakers"][0]["displayName"] == "Yeni Ad"
        assert client.patch("/v1/speakers/CAT_A", json={}).status_code == 422
        assert client.patch("/v1/speakers/NOPE", json={"displayName": "x"}).status_code == 404

        reference_id = references[0]["id"]
        removed = client.delete(f"/v1/speakers/CAT_A/references/{reference_id}")
        assert removed.status_code == 200, removed.text
        remaining = client.get("/v1/speakers/CAT_A/references").json()["references"]
        assert all(item["id"] != reference_id for item in remaining)
        assert any(item["active"] for item in remaining)
        identified = client.post(
            "/v1/identify",
            data={"metric": "cosine"},
            files={"audio_file": ("x.wav", second.read_bytes(), "audio/wav")},
        )
        assert identified.status_code == 200
        assert identified.json()["identity"] == "CAT_A"

        deleted = client.delete("/v1/speakers/CAT_A")
        assert deleted.status_code == 204
        assert client.get("/v1/speakers").json()["speakers"] == []
        hidden = client.get("/v1/speakers?includeInactive=true").json()["speakers"]
        assert [item["externalId"] for item in hidden] == ["CAT_A"]
        assert hidden[0]["active"] == 0
        assert client.delete("/v1/speakers/CAT_A").status_code == 404

        restored = client.post("/v1/speakers/CAT_A/restore")
        assert restored.status_code == 204, restored.text
        assert client.get("/v1/speakers").json()["speakers"][0]["externalId"] == "CAT_A"
        assert client.post("/v1/speakers/CAT_A/restore").status_code == 404


def test_server_rendered_ui_and_compatibility_routes(demo_config):
    with TestClient(create_app(demo_config)) as client:
        root = client.get("/", follow_redirects=True)
        assert root.status_code == 200
        assert "Operatör çalışma alanı" in root.text
        assert "/ui/sources" in root.text
        assert "<style>" not in root.text
        assert 'id="workForm"' not in root.text

        sources = client.get("/ui/sources")
        assert sources.status_code == 200
        assert "Veri kaynakları" in sources.text
        assert "Kaynak ekle" in sources.text
        assert 'hx-post="/ui/sources"' in sources.text

        asset = client.get("/ui/assets/app.css")
        assert asset.status_code == 200
        assert asset.headers["content-type"].startswith("text/css")
        assert ".workflow" in asset.text

        redirects = {
            "/ui": "/ui/workspace",
            "/ui/tools": "/ui/analyze",
            "/ui/speakers": "/ui/catalog",
            "/ui/data": "/ui/sources",
            "/ui/library": "/ui/enroll",
        }
        for url, target in redirects.items():
            redirected = client.get(url, follow_redirects=False)
            assert redirected.status_code == 307, url
            assert redirected.headers["location"] == target, url

        redirected = client.get("/ui/workspace?tab=register&source=abc123", follow_redirects=False)
        assert redirected.status_code == 307
        assert redirected.headers["location"] == "/ui/enroll?source=abc123"
        redirected = client.get("/ui/library?tab=coherence", follow_redirects=False)
        assert redirected.status_code == 307
        assert redirected.headers["location"] == "/ui/catalog#integrity"

        # Retired presentation URLs remain safe redirects for one compatibility window.
        legacy_pages = {
            "/ui/settings": "/ui/admin/settings",
            "/ui/architecture": "/ui/admin/system",
            "/ui/dashboard": "/ui/workspace",
            "/ui/benchmark-details?run=run-1": "/ui/admin/benchmarks?run=run-1",
        }
        for legacy, target in legacy_pages.items():
            redirected = client.get(legacy, follow_redirects=False)
            assert redirected.status_code == 307, legacy
            assert redirected.headers["location"] == target, legacy
        assert client.get("/ui/logo").headers["content-type"] == "image/jpeg"


def test_transcription_endpoint_returns_and_persists_result(demo_config, tone_factory, tmp_path):
    audio = tone_factory("stt.wav", 220)
    app = create_app(demo_config)
    app.state.service_state.get().transcription = TranscriptionService(
        StubSTTEngine(), tmp_path / "transcripts"
    )

    with TestClient(app) as client:
        response = client.post(
            "/v1/transcribe",
            files={"audio_file": ("stt.wav", audio.read_bytes(), "audio/wav")},
        )

    assert response.status_code == 200
    payload = response.json()
    assert payload["transcript"]["text"] == "Deneme metni."
    assert payload["transcript"]["modelName"] == "stub-tr"
    transcripts = list((tmp_path / "transcripts").glob("*/*/transcript.txt"))
    assert len(transcripts) == 1
    assert transcripts[0].read_text(encoding="utf-8") == "Deneme metni.\n"


def test_synthesis_endpoint_returns_audio_and_retains_playback(demo_config, tmp_path):
    demo_config = overlay_config(demo_config, tts={"output_directory": tmp_path / "speech"})
    app = create_app(demo_config)
    app.state.service_state.get().synthesis = SynthesisService(StubTTSEngine(), tmp_path / "speech")

    with TestClient(app) as client:
        response = client.post("/v1/synthesize", json={"text": "Merhaba dünya"})

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["synthesis"]["text"] == "Merhaba dünya"
    assert payload["synthesis"]["modelName"] == "cloud0day3/antalia-mini"
    assert payload["synthesis"]["synthetic"] is True
    assert payload["artifacts"]["audioPath"].endswith("/speech.wav")
    assert "playbackToken" in payload

    wavs = list((tmp_path / "speech").glob("*/*/speech.wav"))
    assert len(wavs) == 1
    metadata = list((tmp_path / "speech").glob("*/*/result.json"))
    assert len(metadata) == 1
    assert '"synthetic": true' in metadata[0].read_text(encoding="utf-8")


def test_synthesis_endpoint_is_unavailable_when_disabled(demo_config):
    app = create_app(demo_config)
    with TestClient(app) as client:
        response = client.post("/v1/synthesize", json={"text": "Merhaba"})

    assert response.status_code == 503


def test_save_configuration_applies_to_session_and_persists(monkeypatch, tmp_path, demo_config):
    monkeypatch.chdir(tmp_path)
    app = create_app(demo_config)
    with TestClient(app) as client:
        payload = client.get("/v1/config").json()["config"]
        payload["audio"]["max_duration_seconds"] = 900
        response = client.post("/v1/config/save", json=payload)

        assert response.status_code == 200, response.text
        assert response.json()["status"] == "SAVED_AND_APPLIED"
        assert client.get("/v1/config").json()["config"]["audio"]["max_duration_seconds"] == 900
        assert (tmp_path / ".gui-local.json").is_file()


def test_benchmark_reports_job_during_slow_model_load(demo_config, monkeypatch):
    import threading
    import time

    from sa_app.api import benchmark_runs

    real_create_services = benchmark_runs.create_services

    def slow_create_services(*args, **kwargs):
        time.sleep(0.5)
        return real_create_services(*args, **kwargs)

    # Both execute_benchmark and the builtin smoke body resolve create_services
    # in the benchmark_runs namespace; patching sa_app.api.app instead would
    # leave the real (fast) loader in place and the job visible for only a few
    # milliseconds, which the 50 ms progress poll can miss entirely.
    monkeypatch.setattr(benchmark_runs, "create_services", slow_create_services)
    app = create_app(demo_config)
    seen: list[dict] = []
    stop = threading.Event()

    def poller():
        client = TestClient(app)
        while not stop.is_set():
            try:
                snapshot = client.get("/v1/jobs/active").json()
            except Exception:
                continue
            if snapshot.get("active"):
                seen.append(snapshot)
            time.sleep(0.05)

    watcher = threading.Thread(target=poller, daemon=True)
    watcher.start()
    with TestClient(app) as client:
        response = client.post(
            "/v1/benchmarks/run",
            json={
                "datasetPath": "__builtin_smoke__",
                "configuration": {"testRuns": 4, "warmupRuns": 0},
            },
        )
        assert response.status_code == 200, response.text
        time.sleep(0.2)
        stop.set()
        watcher.join(timeout=2)
        assert client.get("/v1/jobs/active").json() == {"active": False}

    assert seen, "job was not visible while services were loading"
    assert all(item["kind"] == "benchmark" for item in seen)
    assert any(item["currentFile"] for item in seen)


def test_job_pause_resume_stop_controls(demo_config):
    from sa_app.api.jobs import JobBusyError, JobCancelledError

    app = create_app(demo_config)
    with TestClient(app) as client:
        manager = app.state.job_manager
        manager.set_limits(max_writer_jobs=1)
        handle = manager.begin("enroll", 20, "hazırlanıyor", phase="enroll", controllable=True)
        assert client.get("/v1/jobs/active").json()["state"] == "running"

        paused = client.post("/v1/jobs/pause")
        assert paused.status_code == 200, paused.text
        assert paused.json()["state"] == "paused"
        assert paused.json()["paused"] is True
        assert paused.json()["phase"] == "enroll"
        assert paused.json()["controllable"] is True
        assert client.get("/v1/jobs/active").json()["paused"] is True
        # A paused slot is still busy and pausing twice is a conflict.
        with pytest.raises(JobBusyError):
            manager.begin("benchmark", 1)
        assert client.post("/v1/jobs/pause").status_code == 409

        resumed = client.post("/v1/jobs/resume")
        assert resumed.status_code == 200, resumed.text
        assert resumed.json()["state"] == "running"
        assert client.post("/v1/jobs/resume").status_code == 409

        stopped = client.post("/v1/jobs/stop")
        assert stopped.status_code == 200, stopped.text
        assert stopped.json()["state"] == "cancelled"
        with pytest.raises(JobCancelledError):
            handle.checkpoint()

        manager.finish()
        assert client.get("/v1/jobs/active").json() == {"active": False}
        for action in ("pause", "resume", "stop"):
            assert client.post(f"/v1/jobs/{action}").status_code == 409

        noncontrollable = manager.begin("benchmark", 1, "running")
        for action in ("pause", "resume", "stop"):
            response = client.post(f"/v1/jobs/{action}")
            assert response.status_code == 409
            assert "does not support controls" in response.text
        assert noncontrollable.snapshot()["state"] == "running"
        manager.finish()
        assert noncontrollable.snapshot()["state"] == "completed"


def test_job_cancelled_error_maps_to_409(demo_config):
    from fastapi import FastAPI

    from sa_app.api.exception_handlers import register_handlers
    from sa_app.api.jobs import JobCancelledError

    probe = FastAPI()
    register_handlers(probe)

    @probe.post("/probe/cancel")
    def cancel() -> None:
        raise JobCancelledError("Job was stopped")

    with TestClient(probe) as client:
        response = client.post("/probe/cancel")
    assert response.status_code == 409
    assert response.json() == {"error": "JOB_CANCELLED", "detail": "Job was stopped"}


def test_batch_enrollment_reports_upload_then_enroll_phase(demo_config, tone_factory, monkeypatch):
    import sys
    import threading
    import time

    from sa_app.api import helpers as api_helpers

    api_app_module = sys.modules["sa_app.api.routers.enrollment"]
    real_destination = api_helpers.batch_upload_destination
    real_enroll_batch = api_app_module.enroll_batch

    def slow_destination(*args, **kwargs):
        time.sleep(0.08)
        return real_destination(*args, **kwargs)

    def slow_enroll_batch(*args, **kwargs):
        time.sleep(0.3)
        return real_enroll_batch(*args, **kwargs)

    monkeypatch.setattr(api_helpers, "batch_upload_destination", slow_destination)
    monkeypatch.setattr(api_app_module, "batch_upload_destination", slow_destination)
    monkeypatch.setattr(api_app_module, "enroll_batch", slow_enroll_batch)

    first = tone_factory("first.wav", 300)
    second = tone_factory("second.wav", 600)
    app = create_app(demo_config)
    seen: list[dict] = []
    stop = threading.Event()

    def poller():
        client = TestClient(app)
        while not stop.is_set():
            try:
                snapshot = client.get("/v1/jobs/active").json()
            except Exception:
                continue
            if snapshot.get("active"):
                seen.append(snapshot)
            time.sleep(0.05)

    watcher = threading.Thread(target=poller, daemon=True)
    watcher.start()
    with TestClient(app) as client:
        response = client.post(
            "/v1/enrollment/batch",
            data={
                "source_type": "directory",
                "relative_paths": ["CUSTOMER_001/first.wav", "CUSTOMER_001/second.wav"],
            },
            files=[
                ("audio_files", ("first.wav", first.read_bytes(), "audio/wav")),
                ("audio_files", ("second.wav", second.read_bytes(), "audio/wav")),
            ],
        )
    stop.set()
    watcher.join(timeout=2)

    assert response.status_code == 200, response.text
    phases = {snapshot["phase"] for snapshot in seen}
    assert "upload" in phases, seen
    assert "enroll" in phases, seen
    # The counted unit changes with the phase: 2 uploaded files, 1 enrolled speaker.
    assert {snapshot["total"] for snapshot in seen if snapshot["phase"] == "upload"} == {2}
    assert {snapshot["total"] for snapshot in seen if snapshot["phase"] == "enroll"} == {1}


def test_batch_enrollment_rejects_second_job_while_active(demo_config, tone_factory):
    audio = tone_factory("audio.wav", 300)
    app = create_app(demo_config)
    with TestClient(app) as client:
        app.state.job_manager.set_limits(max_writer_jobs=1)
        app.state.job_manager.begin("enroll", 2, "meşgul")
        response = client.post(
            "/v1/enrollment/batch",
            data={"source_type": "directory", "relative_paths": ["CUSTOMER_001/a.wav"]},
            files=[("audio_files", ("a.wav", audio.read_bytes(), "audio/wav"))],
        )
        assert response.status_code == 409
        assert response.json()["error"] == "JOB_BUSY"


def test_error_responses_share_one_json_shape(demo_config):
    app = create_app(demo_config)
    with TestClient(app) as client:
        unknown_route = client.get("/v1/does-not-exist")
        assert unknown_route.status_code == 404
        assert unknown_route.json() == {"error": "NOT_FOUND", "detail": "Not Found"}

        method = client.delete("/health")
        assert method.status_code == 405
        assert method.json()["error"] == "METHOD_NOT_ALLOWED"
        assert method.headers["allow"]

        playback = client.get("/v1/playback/no-such-token")
        assert playback.status_code == 404
        assert playback.json() == {"error": "NOT_FOUND", "detail": "Playback is expired or missing"}

        missing_upload = client.post("/v1/enrollment", json={})
        assert missing_upload.status_code == 422
        assert missing_upload.json()["error"] == "VALIDATION_ERROR"
        assert isinstance(missing_upload.json()["detail"], list)

        enroll = client.post("/v1/process/enroll", json={"mode": "newPerson"})
        assert enroll.status_code == 422
        assert enroll.json() == {"error": "VALIDATION_ERROR", "detail": "source is required"}


def test_builtin_smoke_endpoint_works_but_is_not_listed(demo_config):
    app = create_app(demo_config)
    with TestClient(app) as client:
        datasets = client.get("/v1/benchmark-datasets").json()["datasets"]
        assert all(item["path"] != "__builtin_smoke__" for item in datasets)

        response = client.post(
            "/v1/benchmarks/run",
            json={
                "datasetPath": "__builtin_smoke__",
                "configuration": {
                    "metric": "cosine",
                    "similarityThreshold": 0.7,
                    "margin": 0.0,
                    "testRuns": 4,
                    "warmupRuns": 0,
                },
            },
        )

        assert response.status_code == 200, response.text
        assert response.json()["report"]["top1Accuracy"] > 0.4
        runs = client.get("/v1/benchmarks").json()["runs"]
        assert len(runs) == 1

        record = runs[0]
        report = record["report"]
        assert report["knownRows"] == 2
        assert report["unknownRows"] == 2
        assert "decisionReasons" in report
        assert report["catalog"]["modelKey"]
        detail = client.get(f"/v1/benchmarks/{record['id']}")
        assert detail.status_code == 200, detail.text
        assert detail.json()["id"] == record["id"]
        assert client.get("/v1/benchmarks/does-not-exist").status_code == 404
        assert client.get("/v1/jobs/active").json() == {"active": False}

        version = client.get("/v1/version").json()
        devices = version["devices"]
        assert set(devices) == {
            "app",
            "embedding",
            "vad",
            "diarization",
            "emotion",
            "transcription",
        }
        assert devices["embedding"] in {"cpu", "cuda"}
        assert devices["transcription"] in {"cpu", "cuda", "disabled"}


def test_benchmark_dataset_list_hides_examples_and_builtin(tmp_path, demo_config, tone_factory):
    monkeypatched_root = tmp_path / "workspace"
    manifests = monkeypatched_root / "data" / "manifests"
    manifests.mkdir(parents=True)
    audio = tone_factory("gercek.wav", 300)
    (manifests / "gercek.csv").write_text(
        f"path,speaker_id,is_known\n{audio},K1,true\n", encoding="utf-8"
    )
    (manifests / "test.example.csv").write_text(
        f"path,speaker_id,is_known\n{audio},K2,true\n", encoding="utf-8"
    )
    import os

    original_cwd = os.getcwd()
    os.chdir(tmp_path / "workspace")
    try:
        app = create_app(demo_config)
        with TestClient(app) as client:
            datasets = client.get("/v1/benchmark-datasets").json()["datasets"]
        names = [item["name"] for item in datasets]
        assert "gercek" in names
        assert all(not name.endswith(".example") for name in names)
        assert all(item["path"] != "__builtin_smoke__" for item in datasets)
    finally:
        os.chdir(original_cwd)


def test_benchmark_run_history_delete_moves_record_to_trash(demo_config):
    app = create_app(demo_config)
    with TestClient(app) as client:
        client.post(
            "/v1/benchmarks/run",
            json={
                "datasetPath": "__builtin_smoke__",
                "configuration": {"testRuns": 4, "warmupRuns": 0},
            },
        )
        run_id = client.get("/v1/benchmarks").json()["runs"][0]["id"]

        deleted = client.delete(f"/v1/benchmarks/{run_id}")
        assert deleted.status_code == 204, deleted.text
        assert client.get("/v1/benchmarks").json()["runs"] == []
        trash_file = demo_config.benchmark.history_directory / "trash" / f"{run_id}.json"
        assert trash_file.is_file()
        assert client.delete(f"/v1/benchmarks/{run_id}").status_code == 404
        assert client.delete("/v1/benchmarks/not-a-valid-id").status_code == 404

        restored = client.post(f"/v1/benchmarks/{run_id}/undelete")
        assert restored.status_code == 204, restored.text
        assert not trash_file.exists()
        assert client.get("/v1/benchmarks").json()["runs"][0]["id"] == run_id
        assert client.post(f"/v1/benchmarks/{run_id}/undelete").status_code == 404
        assert client.post("/v1/benchmarks/nope/undelete").status_code == 404
        assert client.delete("/v1/benchmarks/not-a-valid-id").status_code == 404


def test_benchmark_runs_each_manifest_row_exactly_once(tmp_path, demo_config, tone_factory):
    rows = []
    for index, frequency in enumerate((300, 420, 520, 610, 700), start=1):
        wav = tone_factory(f"once-{index}.wav", frequency)
        rows.append(f"{wav},SPEAKER_{index},true")
    manifest = tmp_path / "bes-satir.csv"
    manifest.write_text("path,speaker_id,is_known\n" + "\n".join(rows) + "\n", encoding="utf-8")
    app = create_app(demo_config)

    with TestClient(app) as client:
        response = client.post(
            "/v1/benchmarks/run",
            json={"datasetPath": str(manifest), "configuration": {"metric": "cosine"}},
        )

        assert response.status_code == 200, response.text
        report = response.json()["report"]
        assert report["files"] == 5
        assert report["knownRows"] == 5
        assert report["unknownRows"] == 0


def test_live_stream_accepts_8khz_pcm16_stereo_and_processes_channels(demo_config):
    app = create_app(demo_config)
    sample_rate = 8_000
    timeline = np.arange(sample_rate // 5, dtype=np.float32) / sample_rate
    left = (10_000 * np.sin(2 * np.pi * 300 * timeline)).astype("<i2")
    right = (10_000 * np.sin(2 * np.pi * 600 * timeline)).astype("<i2")
    interleaved = np.column_stack((left, right)).astype("<i2").tobytes()

    with (
        TestClient(app) as client,
        client.websocket_connect("/v1/stream") as socket,
    ):
        ready = socket.receive_json()
        assert ready["format"] == {
            "encoding": "pcm_s16le",
            "sampleRate": 8000,
            "channels": 2,
            "channelLayout": ["speaker_0", "speaker_1"],
            "frameBytes": 4,
        }
        socket.send_bytes(interleaved)
        assert socket.receive_json()["type"] == "ack"
        socket.send_json({"type": "process"})
        result = socket.receive_json()

    assert result["type"] == "result"
    assert result["processing"]["sampleRate"] == 16000
    assert result["processing"]["channelMode"] == "split_channels"
    assert [item["speakerLabel"] for item in result["speakers"]] == [
        "CHANNEL_0",
        "CHANNEL_1",
    ]


def test_emotion_endpoint_and_opt_in_stream_events(demo_config, tone_factory):
    path = tone_factory("emotion.wav", 440)
    app = create_app(demo_config)
    with TestClient(app) as client:
        response = client.post(
            "/v1/emotion",
            files={"audio_file": ("emotion.wav", path.read_bytes(), "audio/wav")},
        )
        assert response.status_code == 200, response.text
        assert response.json()["tracks"][0]["summary"]["dominantSentiment"] in {
            "positive",
            "negative",
            "neutral",
            "uncertain",
        }

        samples = np.zeros((80_000, 2), dtype="<i2").tobytes()
        with client.websocket_connect("/v1/stream?emotion=true") as socket:
            ready = socket.receive_json()
            assert ready["emotion"]["enabled"] is True
            socket.send_bytes(samples)
            assert socket.receive_json()["type"] == "ack"
            event = socket.receive_json()
            assert event["type"] == "emotion"
            assert event["startSeconds"] == 0
            assert event["endSeconds"] == 10
            assert [track["speakerLabel"] for track in event["tracks"]] == [
                "CHANNEL_0",
                "CHANNEL_1",
            ]


def test_stream_survives_an_emotion_worker_failure(demo_config, monkeypatch):
    """A non-domain error in the emotion worker must not wedge the socket.

    The worker used to catch only SpeakerRecognitionError/ValueError; any other
    exception killed the worker task, the windows it had taken never received
    task_done(), and the next `process` command blocked forever on
    emotion_queue.join() with no error frame and no close.
    """
    app = create_app(demo_config)
    sample_rate = 8_000
    timeline = np.arange(80_000, dtype=np.float32) / sample_rate
    left = (10_000 * np.sin(2 * np.pi * 300 * timeline)).astype("<i2")
    right = (10_000 * np.sin(2 * np.pi * 600 * timeline)).astype("<i2")
    samples = np.column_stack((left, right)).astype("<i2").tobytes()
    with TestClient(app) as client:
        state = app.state.service_state
        with state.lease() as runtime:
            engine = runtime.emotion
            assert engine is not None
            original = engine.analyze_audio
            calls = {"count": 0}

            def flaky_analyze(path, *args, **kwargs):
                calls["count"] += 1
                if calls["count"] == 1:
                    raise OSError("transient window failure")
                return original(path, *args, **kwargs)

            monkeypatch.setattr(engine, "analyze_audio", flaky_analyze)

        with client.websocket_connect("/v1/stream?emotion=true") as socket:
            ready = socket.receive_json()
            assert ready["emotion"]["enabled"] is True
            socket.send_bytes(samples)
            assert socket.receive_json()["type"] == "ack"
            failure = socket.receive_json()
            assert failure["type"] == "error"
            assert failure["error"] == "OSError"
            # The command channel must still answer after the worker failure.
            socket.send_json({"type": "process"})
            result = socket.receive_json()

    assert result["type"] == "result"
    assert calls["count"] >= 2, "the follow-up process never scored the stream"


def test_batch_enrollment_api_accepts_directory_and_manifest_uploads(demo_config, tone_factory):
    first = tone_factory("first.wav", 300)
    second = tone_factory("second.wav", 600)
    app = create_app(demo_config)
    with TestClient(app) as client:
        response = client.post(
            "/v1/enrollment/batch",
            data={
                "source_type": "directory",
                "relative_paths": ["CUSTOMER_001/first.wav", "CUSTOMER_002/second.wav"],
            },
            files=[
                ("audio_files", ("first.wav", first.read_bytes(), "audio/wav")),
                ("audio_files", ("second.wav", second.read_bytes(), "audio/wav")),
            ],
        )
        assert response.status_code == 200, response.text
        assert response.json()["status"] == "COMPLETED"
        assert response.json()["enrolledCount"] == 2

        manifest = (
            "speaker_id,path,display_name\nCUSTOMER_003,audio/first.wav,Üçüncü Kullanıcı\n"
        ).encode()
        response = client.post(
            "/v1/enrollment/batch",
            data={
                "source_type": "manifest",
                "relative_paths": ["audio/first.wav"],
            },
            files=[
                ("audio_files", ("first.wav", first.read_bytes(), "audio/wav")),
                ("manifest_file", ("batch.csv", manifest, "text/csv")),
            ],
        )
        assert response.status_code == 200, response.text
        assert response.json()["status"] == "COMPLETED"
        assert response.json()["items"][0]["displayName"] == "Üçüncü Kullanıcı"
        assert len(client.get("/v1/speakers").json()["speakers"]) == 3


def test_batch_enrollment_api_rejects_path_traversal(demo_config, tone_factory):
    audio = tone_factory("audio.wav", 300)
    app = create_app(demo_config)
    with TestClient(app) as client:
        response = client.post(
            "/v1/enrollment/batch",
            data={"source_type": "directory", "relative_paths": ["../escape.wav"]},
            files=[("audio_files", ("audio.wav", audio.read_bytes(), "audio/wav"))],
        )
        assert response.status_code == 422
        assert response.json()["error"] == "EnrollmentValidationError"


def test_registered_folder_is_shared_by_inventory_enrollment_benchmark_and_identify(
    monkeypatch, tmp_path, demo_config, tone_factory
):
    monkeypatch.chdir(tmp_path)
    dataset = tmp_path / "shared-dataset"
    speaker = dataset / "SHARED_001"
    speaker.mkdir(parents=True)
    audio = tone_factory("shared.wav", 510)
    audio.replace(speaker / "query.wav")
    app = create_app(demo_config)

    with TestClient(app) as client:
        added = client.post(
            "/v1/data-sources",
            json={"name": "Shared", "path": str(dataset), "sourceType": "folder"},
        ).json()["source"]
        inventory = client.get(f"/v1/data-sources/{added['id']}/inventory").json()
        assert inventory["items"][0]["speakerId"] == "SHARED_001"
        assert inventory["items"][0]["files"] == ["SHARED_001/query.wav"]

        enrolled = client.post(
            f"/v1/data-sources/{added['id']}/enroll",
            json={"selection": "selected", "speakerIds": ["SHARED_001"]},
        )
        assert enrolled.status_code == 200, enrolled.text
        assert enrolled.json()["enrolledCount"] == 1

        datasets = client.get("/v1/benchmark-datasets").json()["datasets"]
        assert any(item["path"] == f"__source__:{added['id']}" for item in datasets)
        benchmark = client.post(
            "/v1/benchmarks/run",
            json={
                "datasetPath": f"__source__:{added['id']}",
                "configuration": {"metric": "cosine", "testRuns": 1, "warmupRuns": 0},
            },
        )
        assert benchmark.status_code == 200, benchmark.text
        assert benchmark.json()["report"]["top1Accuracy"] == 1.0

        identified = client.post(
            f"/v1/data-sources/{added['id']}/process",
            json={"operation": "identify", "relativePath": "SHARED_001/query.wav"},
        )
        assert identified.status_code == 200, identified.text
        assert all(item["identity"] == "SHARED_001" for item in identified.json()["results"])


def test_data_source_files_listing_and_audio_streaming(
    monkeypatch, tmp_path, demo_config, tone_factory
):
    monkeypatch.chdir(tmp_path)
    dataset = tmp_path / "play-dataset"
    speaker = dataset / "SPK_001"
    speaker.mkdir(parents=True)
    audio = tone_factory("first.wav", 510)
    audio_bytes = audio.read_bytes()
    audio.replace(speaker / "session-a.wav")
    app = create_app(demo_config)

    with TestClient(app) as client:
        added = client.post(
            "/v1/data-sources",
            json={"name": "Play", "path": str(dataset), "sourceType": "folder"},
        ).json()["source"]
        files = client.get(f"/v1/data-sources/{added['id']}/files").json()
        assert files["sourceType"] == "folder"
        assert files["items"] == [
            {"speakerId": "SPK_001", "fileCount": 1, "files": ["SPK_001/session-a.wav"]}
        ]

        stream = client.get(
            f"/v1/data-sources/{added['id']}/audio",
            params={"path": "SPK_001/session-a.wav"},
        )
        assert stream.status_code == 200, stream.text
        assert stream.headers["content-type"].startswith("audio/wav")
        assert stream.content == audio_bytes

        traversal = client.get(
            f"/v1/data-sources/{added['id']}/audio",
            params={"path": "../outside.wav"},
        )
        assert traversal.status_code == 422

        not_audio = client.get(
            f"/v1/data-sources/{added['id']}/audio",
            params={"path": "SPK_001/session-a.wav.txt"},
        )
        assert not_audio.status_code == 422

        missing_source = client.get("/v1/data-sources/nope/files")
        assert missing_source.status_code == 404
        missing_audio = client.get("/v1/data-sources/nope/audio", params={"path": "x.wav"})
        assert missing_audio.status_code == 404


def test_analysis_batch_upload_reports_progress_and_per_file_results(
    monkeypatch, tmp_path, demo_config, tone_factory
):
    import threading
    import time

    from sa_app.api import inference_executor as executor_module

    monkeypatch.chdir(tmp_path)
    ok_a = tone_factory("batch-a.wav", 300)
    ok_b = tone_factory("batch-b.wav", 300)
    broken = b"this is definitely not audio data"
    app = create_app(demo_config)

    uploads = [
        ("ok-a.wav", ok_a.read_bytes(), "audio/wav"),
        ("ok-b.wav", ok_b.read_bytes(), "audio/wav"),
        ("broken.wav", broken, "audio/wav"),
    ]

    with TestClient(app) as client:
        enrolled = client.post(
            "/v1/enrollment",
            data={"speaker_id": "BATCHA"},
            files=[("audio_files", ("ref.wav", ok_a.read_bytes(), "audio/wav"))],
        )
        assert enrolled.status_code == 200, enrolled.text

        real_run = executor_module.run_operation

        def slow_run(*args, **kwargs):
            time.sleep(0.15)
            return real_run(*args, **kwargs)

        monkeypatch.setattr(executor_module, "run_operation", slow_run)
        seen: list[dict] = []
        stop = threading.Event()

        def poller():
            watcher = TestClient(app)
            while not stop.is_set():
                try:
                    snapshot = watcher.get("/v1/jobs/active").json()
                except Exception:
                    continue
                if snapshot.get("active"):
                    seen.append(snapshot)
                time.sleep(0.05)

        watcher = threading.Thread(target=poller, daemon=True)
        watcher.start()
        response = client.post(
            "/v1/analysis/batch",
            data={
                "operation": "identify",
                "relative_paths": ["ok-a.wav", "ok-b.wav", "broken.wav"],
            },
            files=[("audio_files", item) for item in uploads],
        )
        stop.set()
        watcher.join(timeout=3)
        assert response.status_code == 200, response.text
        assert client.get("/v1/jobs/active").json() == {"active": False}

    body = response.json()
    assert body["total"] == 3
    assert body["completed"] == 2
    assert body["failed"] == 1
    by_file = {item["file"]: item for item in body["results"]}
    assert set(by_file) == {"ok-a.wav", "ok-b.wav", "broken.wav"}
    assert by_file["ok-a.wav"]["status"] == "COMPLETED"
    assert by_file["ok-a.wav"]["identity"] == "BATCHA"
    assert by_file["broken.wav"]["status"] == "ERROR"
    assert by_file["broken.wav"]["error"]

    assert seen, "analysis batch job was not visible while running"
    assert all(item["kind"] == "analysis" for item in seen)
    assert any(item["phase"] == "analyze" for item in seen)


def test_analysis_batch_upload_validation(demo_config, tone_factory):
    audio = tone_factory("only.wav", 300)
    app = create_app(demo_config)
    with TestClient(app) as client:
        no_speaker = client.post(
            "/v1/analysis/batch",
            data={"operation": "verify", "relative_paths": ["only.wav"]},
            files=[("audio_files", ("only.wav", audio.read_bytes(), "audio/wav"))],
        )
        assert no_speaker.status_code == 422

        misaligned = client.post(
            "/v1/analysis/batch",
            data={"operation": "identify"},
            files=[("audio_files", ("a.wav", audio.read_bytes(), "audio/wav"))],
        )
        assert misaligned.status_code == 422


def test_analysis_batch_rejects_stringified_relative_paths(demo_config, tone_factory):
    """Browsers must send one relative_paths field per file; a single comma-joined
    value (what FormData.append(array, ...) produces) must not be accepted."""
    audio = tone_factory("a.wav", 300)
    app = create_app(demo_config)
    with TestClient(app) as client:
        joined = client.post(
            "/v1/analysis/batch",
            data={"operation": "identify", "relative_paths": ["a.wav,other.wav"]},
            files=[
                ("audio_files", ("a.wav", audio.read_bytes(), "audio/wav")),
                ("audio_files", ("other.wav", audio.read_bytes(), "audio/wav")),
            ],
        )
        assert joined.status_code == 422


def test_data_source_process_batch(monkeypatch, tmp_path, demo_config, tone_factory):
    monkeypatch.chdir(tmp_path)
    dataset = tmp_path / "batch-dataset"
    speaker = dataset / "SPK_001"
    speaker.mkdir(parents=True)
    one = tone_factory("one.wav", 510)
    one_bytes = one.read_bytes()
    one.replace(speaker / "session-a.wav")
    tone_factory("two.wav", 510).replace(speaker / "session-b.wav")
    app = create_app(demo_config)

    with TestClient(app) as client:
        added = client.post(
            "/v1/data-sources",
            json={"name": "Batch", "path": str(dataset), "sourceType": "folder"},
        ).json()["source"]
        enrolled = client.post(
            "/v1/enrollment",
            data={"speaker_id": "SPK_001"},
            files=[("audio_files", ("session-a.wav", one_bytes, "audio/wav"))],
        )
        assert enrolled.status_code == 200, enrolled.text

        batch = client.post(
            f"/v1/data-sources/{added['id']}/process-batch",
            json={
                "operation": "identify",
                "paths": ["SPK_001/session-a.wav", "SPK_001/session-b.wav"],
            },
        )
        assert batch.status_code == 200, batch.text
        body = batch.json()
        assert body["total"] == 2
        assert body["completed"] == 2
        assert body["failed"] == 0
        assert {item["file"] for item in body["results"]} == {
            "SPK_001/session-a.wav",
            "SPK_001/session-b.wav",
        }
        assert all(item["status"] == "COMPLETED" for item in body["results"])
        assert all(item["identity"] == "SPK_001" for item in body["results"])

        verify_without_speaker = client.post(
            f"/v1/data-sources/{added['id']}/process-batch",
            json={"operation": "verify", "paths": ["SPK_001/session-a.wav"]},
        )
        assert verify_without_speaker.status_code == 422

        empty_paths = client.post(
            f"/v1/data-sources/{added['id']}/process-batch",
            json={"operation": "identify", "paths": []},
        )
        assert empty_paths.status_code == 422

        traversal = client.post(
            f"/v1/data-sources/{added['id']}/process-batch",
            json={"operation": "identify", "paths": ["../outside.wav"]},
        )
        assert traversal.status_code == 422


def test_library_process_resolves_store_paths_and_rejects_outside(
    tmp_path, demo_config, tone_factory
):
    """Legacy retained audio still processes through the library source.

    Enrolment no longer copies audio into the store, but files written by
    older versions (and purge cleanup) still live there, so the library
    source keeps resolving paths inside the store root and only there.
    """
    from hashlib import sha256

    config = demo_config.model_copy(deep=True)
    audio = tone_factory("lib-ref.wav", 510)
    app = create_app(config)

    with TestClient(app) as client:
        enrolled = client.post(
            "/v1/enrollment",
            data={"speaker_id": "LIBA"},
            files=[("audio_files", ("lib-ref.wav", audio.read_bytes(), "audio/wav"))],
        )
        assert enrolled.status_code == 200, enrolled.text

        # A retained file from before the copy mechanism was removed.
        store_folder = config.paths.enrollment / sha256(b"LIBA").hexdigest()[:24]
        store_folder.mkdir(parents=True, exist_ok=True)
        recording = store_folder / "001_legacy.wav"
        recording.write_bytes(audio.read_bytes())

        processed = client.post(
            "/v1/library/process",
            json={"operation": "identify", "paths": [str(recording)]},
        )
        assert processed.status_code == 200, processed.text
        assert processed.json()["completed"] == 1
        assert processed.json()["results"][0]["identity"] == "LIBA"

        outside = client.post(
            "/v1/library/process",
            json={"operation": "identify", "paths": [str(tmp_path / "other.wav")]},
        )
        assert outside.status_code == 422


def test_analysis_batch_json_data_source_kind(monkeypatch, tmp_path, demo_config, tone_factory):
    """JSON batch bodies on /v1/analysis/batch resolve registered data sources."""
    monkeypatch.chdir(tmp_path)
    dataset = tmp_path / "json-dataset"
    speaker = dataset / "SPK_001"
    speaker.mkdir(parents=True)
    one = tone_factory("one.wav", 510)
    one_bytes = one.read_bytes()
    one.replace(speaker / "session-a.wav")
    tone_factory("two.wav", 510).replace(speaker / "session-b.wav")
    app = create_app(demo_config)

    with TestClient(app) as client:
        added = client.post(
            "/v1/data-sources",
            json={"name": "Batch", "path": str(dataset), "sourceType": "folder"},
        ).json()["source"]
        enrolled = client.post(
            "/v1/enrollment",
            data={"speaker_id": "SPK_001"},
            files=[("audio_files", ("session-a.wav", one_bytes, "audio/wav"))],
        )
        assert enrolled.status_code == 200, enrolled.text

        batch = client.post(
            "/v1/analysis/batch",
            json={
                "operation": "identify",
                "source": {"type": "data-source", "id": added["id"]},
                "paths": ["SPK_001/session-a.wav", "SPK_001/session-b.wav"],
            },
        )
        assert batch.status_code == 200, batch.text
        body = batch.json()
        assert body["total"] == 2
        assert body["completed"] == 2
        assert {item["file"] for item in body["results"]} == {
            "SPK_001/session-a.wav",
            "SPK_001/session-b.wav",
        }
        assert all(item["status"] == "COMPLETED" for item in body["results"])
        assert all(item["identity"] == "SPK_001" for item in body["results"])

        verify_without_speaker = client.post(
            "/v1/analysis/batch",
            json={
                "operation": "verify",
                "source": {"type": "data-source", "id": added["id"]},
                "paths": ["SPK_001/session-a.wav"],
            },
        )
        assert verify_without_speaker.status_code == 422

        missing_id = client.post(
            "/v1/analysis/batch",
            json={
                "operation": "identify",
                "source": {"type": "data-source"},
                "paths": ["SPK_001/session-a.wav"],
            },
        )
        assert missing_id.status_code == 422

        no_source = client.post(
            "/v1/analysis/batch",
            json={"operation": "identify", "paths": ["SPK_001/session-a.wav"]},
        )
        assert no_source.status_code == 422

        bad_type = client.post(
            "/v1/analysis/batch",
            json={"operation": "identify", "source": {"type": "database"}, "paths": ["x.wav"]},
        )
        assert bad_type.status_code == 422

        traversal = client.post(
            "/v1/analysis/batch",
            json={
                "operation": "identify",
                "source": {"type": "data-source", "id": added["id"]},
                "paths": ["../outside.wav"],
            },
        )
        assert traversal.status_code == 422


def test_analysis_batch_json_library_kind(tmp_path, demo_config, tone_factory):
    """JSON batch bodies on /v1/analysis/batch resolve enrollment store paths."""
    from hashlib import sha256

    config = demo_config.model_copy(deep=True)
    audio = tone_factory("lib-json.wav", 510)
    app = create_app(config)

    with TestClient(app) as client:
        enrolled = client.post(
            "/v1/enrollment",
            data={"speaker_id": "LIBB"},
            files=[("audio_files", ("lib-json.wav", audio.read_bytes(), "audio/wav"))],
        )
        assert enrolled.status_code == 200, enrolled.text
        # A retained file from before the copy mechanism was removed.
        store_folder = config.paths.enrollment / sha256(b"LIBB").hexdigest()[:24]
        store_folder.mkdir(parents=True, exist_ok=True)
        recording = store_folder / "001_legacy.wav"
        recording.write_bytes(audio.read_bytes())

        processed = client.post(
            "/v1/analysis/batch",
            json={
                "operation": "identify",
                "source": {"type": "library"},
                "paths": [str(recording)],
            },
        )
        assert processed.status_code == 200, processed.text
        body = processed.json()
        assert body["completed"] == 1
        assert body["results"][0]["identity"] == "LIBB"

        outside = client.post(
            "/v1/analysis/batch",
            json={
                "operation": "identify",
                "source": {"type": "library"},
                "paths": [str(tmp_path / "other.wav")],
            },
        )
        assert outside.status_code == 422


def test_data_sources_list_reports_library_store(demo_config):
    """GET /v1/data-sources exposes the enrollment store as a library source."""
    app = create_app(demo_config)
    with TestClient(app) as client:
        sources = client.get("/v1/data-sources").json()["sources"]
        store = next(item for item in sources if item["id"] == "library-store")
        assert store["sourceType"] == "library"
        assert store["managed"] is False
        # No enrolment path writes to the store anymore; the folder only holds
        # audio retained by older versions.
        assert store["enabled"] is False
        assert store["path"] == str(demo_config.paths.enrollment.resolve())
        # The listing contract (and the Kaynaklar panel) expects every item to
        # carry the stats shape; the store is informational and unprobed.
        assert set(store["stats"]) == {
            "fileCount",
            "speakerCount",
            "totalBytes",
            "totalDurationSeconds",
        }
        assert all(isinstance(store["stats"][key], int | float) for key in store["stats"])


def test_upload_playback_retain_serve_and_expiry(tmp_path, demo_config, tone_factory):
    audio = tone_factory("retained.wav", 300)
    app = create_app(demo_config)

    with TestClient(app) as client:
        retained = client.post(
            "/v1/playback/retain",
            files={"audio_file": ("retained.wav", audio.read_bytes(), "audio/wav")},
        )
        assert retained.status_code == 200, retained.text
        token = retained.json()["playbackToken"]

        served = client.get(f"/v1/playback/{token}")
        assert served.status_code == 200, served.text
        assert served.headers["content-type"].startswith("audio/wav")
        assert served.content == audio.read_bytes()

        unknown = client.get("/v1/playback/does-not-exist")
        assert unknown.status_code == 404


def test_upload_payloads_report_client_filename_not_temp_name(demo_config, tone_factory):
    """S1-7 regression guard: uploaded analysis results must name the client's
    file, not the server-side temp file the upload landed in."""
    path = tone_factory("kayit.wav", 440)
    app = create_app(demo_config)

    with TestClient(app) as client:
        processed = client.post(
            "/v1/process",
            files={"audio_file": ("kayit.wav", path.read_bytes(), "audio/wav")},
        )
        assert processed.status_code == 200, processed.text
        assert processed.json()["file"] == "kayit.wav"
        if "emotion" in processed.json():
            assert processed.json()["emotion"]["file"] == "kayit.wav"

        emotion = client.post(
            "/v1/emotion",
            files={"audio_file": ("kayit.wav", path.read_bytes(), "audio/wav")},
        )
        assert emotion.status_code == 200, emotion.text
        assert emotion.json()["file"] == "kayit.wav"


def test_identify_and_process_return_playback_token(demo_config, tone_factory):
    path = tone_factory("id-play.wav", 300)
    app = create_app(demo_config)

    with TestClient(app) as client:
        enrolled = client.post(
            "/v1/enrollment",
            data={"speaker_id": "PLAYA"},
            files=[("audio_files", ("id-play.wav", path.read_bytes(), "audio/wav"))],
        )
        assert enrolled.status_code == 200, enrolled.text

        identified = client.post(
            "/v1/identify",
            files={"audio_file": ("id-play.wav", path.read_bytes(), "audio/wav")},
        )
        assert identified.status_code == 200, identified.text
        assert identified.json()["identity"] == "PLAYA"
        token = identified.json()["playbackToken"]
        served = client.get(f"/v1/playback/{token}")
        assert served.status_code == 200
        assert served.content == path.read_bytes()

        processed = client.post(
            "/v1/process",
            files={"audio_file": ("id-play.wav", path.read_bytes(), "audio/wav")},
        )
        assert processed.status_code == 200, processed.text
        assert processed.json()["processing"]["embeddingModel"] == "fake_deterministic"
        assert processed.json()["playbackToken"]


def test_data_source_picker_and_moved_path_update(monkeypatch, tmp_path, demo_config, tone_factory):
    monkeypatch.chdir(tmp_path)
    original = tmp_path / "original-source"
    moved = tmp_path / "moved-source"
    original.mkdir()
    tone_factory("picked.wav", 440).replace(original / "sample.wav")
    app = create_app(demo_config)
    sources_router = __import__("sa_app.api.routers.sources", fromlist=["select_local_path"])
    monkeypatch.setattr(sources_router, "select_local_path", lambda *_: original)

    with TestClient(app) as client:
        picked = client.post("/v1/data-sources/select-path", json={"sourceType": "folder"})
        assert picked.json() == {"status": "SELECTED", "path": str(original)}
        source = client.post(
            "/v1/data-sources",
            json={"name": "Original", "path": str(original), "sourceType": "folder"},
        ).json()["source"]
        original.rename(moved)
        updated = client.patch(
            f"/v1/data-sources/{source['id']}",
            json={"name": "Moved", "path": str(moved), "sourceType": "folder"},
        )
        assert updated.status_code == 200, updated.text
        assert updated.json()["source"]["name"] == "Moved"
        assert updated.json()["source"]["path"] == str(moved)


def test_data_source_paths_are_guarded_by_configuration(tmp_path, demo_config):
    demo_config = overlay_config(
        demo_config,
        api={"allow_local_file_dialog": False, "allowed_data_roots": [tmp_path / "allowed"]},
    )
    app = create_app(demo_config)

    with TestClient(app) as client:
        picker = client.post("/v1/data-sources/select-path", json={"sourceType": "folder"})
        assert picker.status_code == 403
        rejected = client.post(
            "/v1/data-sources",
            json={"name": "Outside", "path": str(tmp_path), "sourceType": "folder"},
        )
        assert rejected.status_code == 422
        assert "allowed_data_roots" in rejected.json()["detail"]
        configuration = client.get("/v1/config").json()["config"]
        configuration["api"]["allowed_data_roots"] = [str(tmp_path)]
        widened = client.post("/v1/config/apply", json=configuration)
        assert widened.status_code == 200, widened.text
        newly_allowed = tmp_path / "newdir"
        newly_allowed.mkdir()
        added_after_widening = client.post(
            "/v1/data-sources",
            json={"name": "NewRoot", "path": str(newly_allowed), "sourceType": "folder"},
        )
        assert added_after_widening.status_code == 200, added_after_widening.text

        tightened = client.get("/v1/config").json()["config"]
        tightened["api"]["allowed_data_roots"] = [str(tmp_path / "allowed" / "inner")]
        applied_tightened = client.post("/v1/config/apply", json=tightened)
        assert applied_tightened.status_code == 200, applied_tightened.text
        narrowed_away = client.post(
            "/v1/data-sources",
            json={"name": "Sibling", "path": str(tmp_path / "other"), "sourceType": "folder"},
        )
        assert narrowed_away.status_code == 422
        assert "allowed_data_roots" in narrowed_away.json()["detail"]

        manifest = tmp_path / "outside.csv"
        manifest.write_text("path,speaker_id,is_known\n", encoding="utf-8")
        benchmark = client.post(
            "/v1/benchmarks/run",
            json={"datasetPath": str(manifest), "configuration": {}},
        )
        assert benchmark.status_code == 422
        assert "allowed_data_roots" in benchmark.json()["detail"]


def test_data_source_speaker_pattern_merges_sessions_end_to_end(
    tmp_path, demo_config, tone_factory
):
    pattern = r"^([^-]+)-\d{8}-[^-]+$"
    root = tmp_path / "voxforge"
    for name in ("aliperk-20150308-yyz", "aliperk-20150309-aab", "TR-x-20170211-ccr"):
        session = root / name / "wav"
        session.mkdir(parents=True)
        tone_factory(f"{name}.wav", 300).replace(session / "tr-0001.wav")
    app = create_app(demo_config)

    with TestClient(app) as client:
        preview = client.get(
            "/v1/data-sources/preview-speakers",
            params={"path": str(root), "pattern": pattern},
        ).json()
        assert [item["speakerId"] for item in preview["speakers"]] == ["aliperk"]
        assert preview["speakers"][0]["fileCount"] == 2
        assert preview["ignoredFolders"] == ["TR-x-20170211-ccr"]

        added = client.post(
            "/v1/data-sources",
            json={
                "name": "VoxForge",
                "path": str(root),
                "sourceType": "folder",
                "speakerIdPattern": pattern,
            },
        ).json()["source"]
        assert added["stats"]["speakerCount"] == 1
        assert added["stats"]["fileCount"] == 2

        inventory = client.get(f"/v1/data-sources/{added['id']}/inventory").json()
        assert [item["speakerId"] for item in inventory["items"]] == ["aliperk"]

        enrolled = client.post(
            f"/v1/data-sources/{added['id']}/enroll",
            json={"selection": "all"},
        )
        assert enrolled.status_code == 200, enrolled.text
        assert enrolled.json()["enrolledCount"] == 1
        assert enrolled.json()["items"][0]["speakerId"] == "aliperk"

        renamed = client.patch(
            f"/v1/data-sources/{added['id']}",
            json={"speakerIdPattern": ""},
        )
        assert renamed.status_code == 200, renamed.text
        assert renamed.json()["source"]["speakerIdPattern"] is None
        assert renamed.json()["source"]["stats"]["speakerCount"] == 3


def test_data_source_browser_lists_all_entries_within_allowed_roots(tmp_path, demo_config):
    demo_config = overlay_config(demo_config, api={"allowed_data_roots": [tmp_path / "kayitlar"]})
    root = tmp_path / "kayitlar"
    (root / "muzik" / "derin").mkdir(parents=True)
    (root / ".gizli").mkdir()
    (root / "notlar.txt").write_text("x", encoding="utf-8")
    (root / "katalog.db").write_text("", encoding="utf-8")
    app = create_app(demo_config)

    with TestClient(app) as client:
        roots_view = client.get("/v1/data-sources/browse").json()
        assert roots_view["path"] is None
        assert [item["name"] for item in roots_view["directories"]] == ["kayitlar"]

        listing = client.get(
            "/v1/data-sources/browse",
            params={"sourceType": "folder", "path": str(root)},
        ).json()
        # Nothing is filtered: dotfolders, files of any extension and symlinks
        # all show up, directories first.
        assert [item["name"] for item in listing["directories"]] == [".gizli", "muzik"]
        assert [item["name"] for item in listing["files"]] == ["katalog.db", "notlar.txt"]
        assert listing["parent"] is None

        nested = client.get(
            "/v1/data-sources/browse",
            params={"sourceType": "folder", "path": str(root / "muzik")},
        ).json()
        assert [item["name"] for item in nested["directories"]] == ["derin"]
        assert nested["files"] == []
        assert nested["parent"] == str(root)

        database = client.get(
            "/v1/data-sources/browse",
            params={"sourceType": "database", "path": str(root)},
        ).json()
        assert [item["name"] for item in database["files"]] == ["katalog.db", "notlar.txt"]

        outside = client.get(
            "/v1/data-sources/browse",
            params={"sourceType": "folder", "path": str(tmp_path)},
        )
        assert outside.status_code == 422
        assert "allowed_data_roots" in outside.json()["detail"]

        missing = client.get(
            "/v1/data-sources/browse",
            params={"sourceType": "folder", "path": str(root / "yok")},
        )
        assert missing.status_code == 422

        invalid = client.get(
            "/v1/data-sources/browse",
            params={"sourceType": "printer"},
        )
        assert invalid.status_code == 422


def test_registered_database_profiles_can_be_imported_into_active_catalog(
    monkeypatch, tmp_path, demo_config, tone_factory
):
    monkeypatch.chdir(tmp_path)
    audio = tone_factory("database-source.wav", 640)
    source_config = overlay_config(
        demo_config,
        paths={"database": tmp_path / "source.db", "index": tmp_path / "source.faiss"},
    )
    with TestClient(create_app(source_config)) as source_client:
        enrolled = source_client.post(
            "/v1/enrollment",
            data={"speaker_id": "DB_001", "display_name": "Veritabanı Kaydı"},
            files=[("audio_files", (audio.name, audio.read_bytes(), "audio/wav"))],
        )
        assert enrolled.status_code == 200, enrolled.text

    active_config = overlay_config(
        demo_config,
        paths={"database": tmp_path / "active.db", "index": tmp_path / "active.faiss"},
    )
    with TestClient(create_app(active_config)) as client:
        added = client.post(
            "/v1/data-sources",
            json={
                "name": "Source DB",
                "path": str(source_config.paths.database),
                "sourceType": "database",
            },
        ).json()["source"]
        inventory = client.get(f"/v1/data-sources/{added['id']}/inventory").json()
        assert inventory["items"] == [
            {"speakerId": "DB_001", "displayName": "Veritabanı Kaydı", "profileCount": 1}
        ]

        imported = client.post(
            f"/v1/data-sources/{added['id']}/enroll",
            json={"selection": "all"},
        )
        assert imported.status_code == 200, imported.text
        assert imported.json()["enrolledCount"] == 1
        identified = client.post(
            "/v1/identify",
            data={"metric": "cosine"},
            files={"audio_file": (audio.name, audio.read_bytes(), "audio/wav")},
        )
        assert identified.status_code == 200, identified.text
        assert identified.json()["identity"] == "DB_001"


def test_centroid_enrollment_does_not_persist_reference_evidence(demo_config, tone_factory):
    config = demo_config.model_copy(deep=True)
    config = overlay_config(config, enrollment={"aggregation": "centroid"})
    path = tone_factory("centroid.wav", 720)
    app = create_app(config)
    with TestClient(app) as client:
        response = client.post(
            "/v1/enrollment",
            data={"speaker_id": "CENTROID_ONLY"},
            files=[("audio_files", ("centroid.wav", path.read_bytes(), "audio/wav"))],
        )
        assert response.status_code == 200, response.text
        runtime = app.state.service_state.get()
        assert runtime.repository.list_profiles(runtime.embedder.model_key)
        assert runtime.repository.list_references(runtime.embedder.model_key) == []


def test_speaker_list_includes_model_provenance_aggregates(demo_config, tone_factory):
    demo_config = overlay_config(demo_config, enrollment={"aggregation": "multi_reference"})
    path = tone_factory("prov.wav", 300)
    app = create_app(demo_config)
    with TestClient(app) as client:
        enrolled = client.post(
            "/v1/enrollment",
            data={"speaker_id": "PROV", "display_name": "Provenance"},
            files=[("audio_files", ("prov.wav", path.read_bytes(), "audio/wav"))],
        )
        assert enrolled.status_code == 200, enrolled.text
        speaker = client.get("/v1/speakers").json()["speakers"][0]
        assert speaker["externalId"] == "PROV"
        assert speaker["models"] == [
            {
                "modelKey": "fake_deterministic",
                "dimension": speaker["models"][0]["dimension"],
                "profileCount": 1,
                "referenceCount": 1,
            }
        ]
        models = client.get("/v1/embedding-models").json()["models"]
        fake = next(item for item in models if item["key"] == "fake_deterministic")
        assert "label" in fake and "approach" in fake


def test_enrollment_new_person_mode_generates_unique_ids(demo_config, tone_factory):
    first = tone_factory("np1.wav", 300)
    second = tone_factory("np2.wav", 420)
    app = create_app(demo_config)
    with TestClient(app) as client:
        payloads = [
            {"speaker_id": "Ali Kaya", "display_name": "Ali Kaya", "mode": "newPerson"},
        ]
        generated = []
        for wav in (first, second):
            data = dict(payloads[0])
            files = [("audio_files", (wav.name, wav.read_bytes(), "audio/wav"))]
            response = client.post("/v1/enrollment", data=data, files=files)
            assert response.status_code == 200, response.text
            body = response.json()
            assert body["generatedId"] is True
            generated.append(body["speakerId"])
        assert len(set(generated)) == 2
        assert all(item.startswith("ali-kaya-") for item in generated)
        speakers = client.get("/v1/speakers?includeInactive=true").json()["speakers"]
        names = sorted(item["displayName"] for item in speakers)
        ids = {item["externalId"] for item in speakers}
        assert names == ["Ali Kaya", "Ali Kaya"]
        assert ids == set(generated)


def test_bulk_delete_and_restore_speakers(demo_config, tone_factory):
    paths = [tone_factory(f"bulk{index}.wav", 200 + 40 * index) for index in range(3)]
    app = create_app(demo_config)
    with TestClient(app) as client:
        for index, wav in enumerate(paths):
            enrolled = client.post(
                "/v1/enrollment",
                data={"speaker_id": f"BULK_{index}"},
                files=[("audio_files", (wav.name, wav.read_bytes(), "audio/wav"))],
            )
            assert enrolled.status_code == 200, enrolled.text

        invalid = client.post(
            "/v1/speakers/bulk",
            json={"action": "explode", "speakerIds": ["BULK_0"]},
        )
        assert invalid.status_code == 422

        missing = client.post(
            "/v1/speakers/bulk",
            json={"action": "delete", "speakerIds": ["BULK_0", "GHOST"]},
        )
        assert missing.status_code == 404

        deleted = client.post(
            "/v1/speakers/bulk",
            json={"action": "delete", "speakerIds": ["BULK_0", "BULK_1"]},
        )
        assert deleted.status_code == 200, deleted.text
        assert sorted(deleted.json()["changed"]) == ["BULK_0", "BULK_1"]
        active = client.get("/v1/speakers").json()["speakers"]
        assert [item["externalId"] for item in active] == ["BULK_2"]
        hidden = client.get("/v1/speakers?includeInactive=true").json()["speakers"]
        assert sum(1 for item in hidden if not item["active"]) == 2

        restored = client.post(
            "/v1/speakers/bulk",
            json={"action": "restore", "speakerIds": ["BULK_0", "BULK_2"]},
        )
        assert restored.status_code == 200, restored.text
        assert restored.json()["changed"] == ["BULK_0"]
        assert restored.json()["unchanged"] == ["BULK_2"]
        active = client.get("/v1/speakers").json()["speakers"]
        assert sorted(item["externalId"] for item in active) == ["BULK_0", "BULK_2"]


def test_merge_speakers_moves_references_and_recomputes_centroid(demo_config, tone_factory):
    demo_config = overlay_config(demo_config, enrollment={"aggregation": "multi_reference"})
    source_tones = [tone_factory("mrg-s1.wav", 300), tone_factory("mrg-s2.wav", 330)]
    target_tone = tone_factory("mrg-t1.wav", 620)
    app = create_app(demo_config)
    with TestClient(app) as client:
        for wav in source_tones:
            enrolled = client.post(
                "/v1/enrollment",
                data={"speaker_id": "MRG_SRC"},
                files=[("audio_files", (wav.name, wav.read_bytes(), "audio/wav"))],
            )
            assert enrolled.status_code == 200, enrolled.text
        enrolled = client.post(
            "/v1/enrollment",
            data={"speaker_id": "MRG_TGT", "display_name": None},
            files=[("audio_files", ("mrg-t1.wav", target_tone.read_bytes(), "audio/wav"))],
        )
        assert enrolled.status_code == 200, enrolled.text

        self_merge = client.post(
            "/v1/speakers/merge",
            json={"sourceId": "MRG_TGT", "targetId": "MRG_TGT"},
        )
        assert self_merge.status_code == 422

        unknown = client.post(
            "/v1/speakers/merge",
            json={"sourceId": "GHOST", "targetId": "MRG_TGT"},
        )
        assert unknown.status_code == 404

        merged = client.post(
            "/v1/speakers/merge",
            json={"sourceId": "MRG_SRC", "targetId": "MRG_TGT"},
        )
        assert merged.status_code == 200, merged.text
        summary = merged.json()["summary"]
        assert summary["movedReferenceCount"] == 2
        assert summary["droppedDuplicateCount"] == 0
        assert summary["modelKeys"] == ["fake_deterministic"]
        assert merged.json()["activeReferenceCount"] >= 3

        remaining = client.get("/v1/speakers").json()["speakers"]
        assert [item["externalId"] for item in remaining] == ["MRG_TGT"]
        references = client.get("/v1/speakers/MRG_TGT/references").json()["references"]
        assert len(references) == 3

        identified = client.post(
            "/v1/identify",
            data={"metric": "cosine"},
            files={"audio_file": ("q.wav", source_tones[0].read_bytes(), "audio/wav")},
        )
        assert identified.status_code == 200
        assert identified.json()["identity"] == "MRG_TGT"


def test_sub_center_enrollment_persists_and_migrates(demo_config, tone_factory):
    import sqlite3

    demo_config = overlay_config(demo_config, enrollment={"aggregation": "sub_center"})
    first = tone_factory("sub-a1.wav", 300)
    second = tone_factory("sub-a2.wav", 420)
    app = create_app(demo_config)

    with TestClient(app) as client:
        enrollment = client.post(
            "/v1/enrollment",
            data={"speaker_id": "SUB_A", "display_name": "Alt Merkez"},
            files=[
                ("audio_files", (first.name, first.read_bytes(), "audio/wav")),
                ("audio_files", (second.name, second.read_bytes(), "audio/wav")),
            ],
        )
        assert enrollment.status_code == 200, enrollment.text
        assert enrollment.json()["status"] == "ENROLLED"

        config_payload = client.get("/v1/config").json()["config"]
        assert config_payload["enrollment"]["aggregation"] == "sub_center"
        assert config_payload["enrollment"]["max_sub_centers"] == 3
        assert config_payload["enrollment"]["sub_center_split_threshold"] == 0.15

        identified = client.post(
            "/v1/identify",
            data={"metric": "cosine"},
            files={"audio_file": ("q.wav", first.read_bytes(), "audio/wav")},
        )
        assert identified.status_code == 200
        assert identified.json()["identity"] == "SUB_A"

        rebuilt = client.post("/v1/index/rebuild")
        assert rebuilt.status_code == 200, rebuilt.text
        assert rebuilt.json()["catalogRevision"] > 0

    with sqlite3.connect(demo_config.paths.database) as connection:
        connection.row_factory = sqlite3.Row
        count = connection.execute("SELECT COUNT(*) FROM speaker_sub_centers").fetchone()[0]
    assert count >= 1


def test_switching_to_centroid_clears_persisted_sub_centers(demo_config, tone_factory):
    demo_config = overlay_config(demo_config, enrollment={"aggregation": "sub_center"})
    tone = tone_factory("clear-a1.wav", 300)
    app = create_app(demo_config)

    with TestClient(app) as client:
        enrolled = client.post(
            "/v1/enrollment",
            data={"speaker_id": "CLEAR_A"},
            files=[("audio_files", (tone.name, tone.read_bytes(), "audio/wav"))],
        )
        assert enrolled.status_code == 200, enrolled.text

    demo_config = overlay_config(demo_config, enrollment={"aggregation": "centroid"})
    app = create_app(demo_config)
    with TestClient(app) as client:
        assert client.get("/v1/config").json()["config"]["enrollment"]["aggregation"] == "centroid"
        assert client.post("/v1/index/rebuild").status_code == 200

    import sqlite3

    with sqlite3.connect(demo_config.paths.database) as connection:
        count = connection.execute("SELECT COUNT(*) FROM speaker_sub_centers").fetchone()[0]
    assert count == 0


def test_process_enroll_saves_detected_speaker_and_merges_into_existing(demo_config, tone_factory):
    path = tone_factory("detected.wav", 300)
    app = create_app(demo_config)

    with TestClient(app) as client:
        enrolled = client.post(
            "/v1/enrollment",
            data={"speaker_id": "TARGET"},
            files=[("audio_files", ("target.wav", path.read_bytes(), "audio/wav"))],
        )
        assert enrolled.status_code == 200, enrolled.text

        processed = client.post(
            "/v1/process",
            files={"audio_file": ("detected.wav", path.read_bytes(), "audio/wav")},
        )
        assert processed.status_code == 200, processed.text
        token = processed.json()["playbackToken"]
        label = processed.json()["speakers"][0]["speakerLabel"]

        saved = client.post(
            "/v1/process/enroll",
            json={
                "source": {"token": token},
                "speakerLabel": label,
                "mode": "newPerson",
                "displayName": "Detected Ali",
            },
        )
        assert saved.status_code == 200, saved.text
        payload = saved.json()
        assert payload["generatedId"] is True
        assert payload["speakerId"].startswith("detected-ali")
        assert payload["referenceCount"] >= 1
        assert payload["clipCount"] >= 1

        merged = client.post(
            "/v1/process/enroll",
            json={
                "source": {"token": token},
                "speakerLabel": label,
                "mode": "existing",
                "speakerId": "TARGET",
            },
        )
        assert merged.status_code == 200, merged.text
        assert merged.json()["speakerId"] == "TARGET"
        assert merged.json()["addedReferenceCount"] >= 1

        unknown_label = client.post(
            "/v1/process/enroll",
            json={
                "source": {"token": token},
                "speakerLabel": "NOT_A_LABEL",
                "mode": "newPerson",
            },
        )
        assert unknown_label.status_code == 422

        missing_target = client.post(
            "/v1/process/enroll",
            json={
                "source": {"token": token},
                "speakerLabel": label,
                "mode": "existing",
                "speakerId": "DOES_NOT_EXIST",
            },
        )
        assert missing_target.status_code == 404

    with TestClient(app) as client:
        missing = client.post(
            "/v1/process/enroll",
            json={
                "source": {"token": "no-such-token"},
                "speakerLabel": "SPEAKER_00",
                "mode": "newPerson",
            },
        )
        assert missing.status_code == 410

        invalid_mode = client.post(
            "/v1/process/enroll",
            json={
                "source": {"token": "no-such-token"},
                "speakerLabel": "SPEAKER_00",
                "mode": "sideways",
            },
        )
        assert invalid_mode.status_code == 422

        no_source = client.post(
            "/v1/process/enroll",
            json={"speakerLabel": "SPEAKER_00", "mode": "newPerson"},
        )
        assert no_source.status_code == 422


def test_process_enroll_bypasses_registration_hard_filter(demo_config, tone_factory):
    # The 120s registration floor normally rejects short recordings; the
    # detected-speaker save feeds already-vetted speech slices, so the hard
    # filter must not apply to it.
    demo_config = overlay_config(demo_config, enrollment={"hard_filtering": True})
    path = tone_factory("short-detect.wav", 300)
    app = create_app(demo_config)

    with TestClient(app) as client:
        processed = client.post(
            "/v1/process",
            files={"audio_file": ("short-detect.wav", path.read_bytes(), "audio/wav")},
        )
        assert processed.status_code == 200, processed.text
        token = processed.json()["playbackToken"]
        label = processed.json()["speakers"][0]["speakerLabel"]

        saved = client.post(
            "/v1/process/enroll",
            json={"source": {"token": token}, "speakerLabel": label, "mode": "newPerson"},
        )
        assert saved.status_code == 200, saved.text
        assert saved.json()["referenceCount"] >= 1


def test_folder_batch_process_retains_tree_for_detected_speaker_enroll(demo_config, tone_factory):
    path = tone_factory("batch-process.wav", 300)
    app = create_app(demo_config)

    with TestClient(app) as client:
        batch = client.post(
            "/v1/analysis/batch",
            data={
                "operation": "process",
                "relative_paths": ["subfolder/batch-process.wav"],
            },
            files=[("audio_files", ("batch-process.wav", path.read_bytes(), "audio/wav"))],
        )
        assert batch.status_code == 200, batch.text
        body = batch.json()
        assert body["retentionToken"]
        assert body["results"][0]["status"] == "COMPLETED"
        row = body["results"][0]
        label = row["speakers"][0]["speakerLabel"]

        saved = client.post(
            "/v1/process/enroll",
            json={
                "source": {"token": body["retentionToken"], "path": row["sourcePath"]},
                "speakerLabel": label,
                "mode": "newPerson",
            },
        )
        assert saved.status_code == 200, saved.text
        assert saved.json()["generatedId"] is True

        path_escape = client.post(
            "/v1/process/enroll",
            json={
                "source": {"token": body["retentionToken"], "path": "../outside.wav"},
                "speakerLabel": label,
                "mode": "newPerson",
            },
        )
        assert path_escape.status_code == 422


def test_process_enroll_accepts_library_store_path_reference(tmp_path, demo_config, tone_factory):
    from hashlib import sha256

    config = demo_config.model_copy(deep=True)
    audio = tone_factory("lib-detected.wav", 300)
    app = create_app(config)

    with TestClient(app) as client:
        enrolled = client.post(
            "/v1/enrollment",
            data={"speaker_id": "LIBSAVE"},
            files=[("audio_files", ("lib-detected.wav", audio.read_bytes(), "audio/wav"))],
        )
        assert enrolled.status_code == 200, enrolled.text

        processed = client.post(
            "/v1/process",
            files={"audio_file": ("lib-detected.wav", audio.read_bytes(), "audio/wav")},
        )
        assert processed.status_code == 200, processed.text
        assert processed.json()["playbackToken"]
        label = processed.json()["speakers"][0]["speakerLabel"]

        # A retained file from before the copy mechanism was removed.
        store_folder = config.paths.enrollment / sha256(b"LIBSAVE").hexdigest()[:24]
        store_folder.mkdir(parents=True, exist_ok=True)
        stored = store_folder / "001_legacy.wav"
        stored.write_bytes(audio.read_bytes())

        saved = client.post(
            "/v1/process/enroll",
            json={
                "source": {"path": str(stored)},
                "speakerLabel": label,
                "mode": "newPerson",
                "displayName": "Lib Path Save",
            },
        )
        assert saved.status_code == 200, saved.text
        assert saved.json()["speakerId"].startswith("lib-path-save")

        outside = client.post(
            "/v1/process/enroll",
            json={
                "source": {"path": str(tmp_path / "outside.wav")},
                "speakerLabel": label,
                "mode": "newPerson",
            },
        )
        assert outside.status_code == 422


def test_purge_speaker_erases_speaker_end_to_end(demo_config, tone_factory):
    """The erasure workflow over the API: soft delete keeps the row for the
    review page, then purge removes it for good — the speaker, its references
    and every trace disappear, and a second purge is a 404."""
    demo_config = overlay_config(
        demo_config, enrollment={"aggregation": "multi_reference", "min_total_speech_seconds": 0.1}
    )
    app = create_app(demo_config)
    with TestClient(app) as client:
        response = client.post(
            "/v1/enrollment",
            data={"speaker_id": "ERASE_ME", "display_name": "Erase Me"},
            files=[
                ("audio_files", (wav.name, wav.read_bytes(), "audio/wav"))
                for wav in [tone_factory("erase-a.wav", 300, duration=1.0)]
            ],
        )
        assert response.status_code == 200, response.text

        deleted = client.delete("/v1/speakers/ERASE_ME")
        assert deleted.status_code == 204
        assert any(
            item["externalId"] == "ERASE_ME"
            for item in client.get("/v1/speakers?includeInactive=true").json()["speakers"]
        )

        purged = client.post("/v1/speakers/ERASE_ME/purge")
        assert purged.status_code == 200, purged.text
        summary = purged.json()
        assert summary["status"] == "PURGED"
        assert summary["referenceCount"] >= 1
        assert summary["profileCount"] == 1

        assert all(
            item["externalId"] != "ERASE_ME"
            for item in client.get("/v1/speakers?includeInactive=true").json()["speakers"]
        )
        assert client.get("/v1/speakers/ERASE_ME").status_code == 404
        assert client.post("/v1/speakers/ERASE_ME/purge").status_code == 404


def test_decision_audit_records_verify_identify_and_process(demo_config, tone_factory):
    """Identity decisions leave a durable trail: who matched whom, when, with
    which score and threshold, readable back through /v1/audit/decisions."""
    path = tone_factory("audit.wav", 300)
    app = create_app(demo_config)

    with TestClient(app) as client:
        enrolled = client.post(
            "/v1/enrollment",
            data={"speaker_id": "AUDIT_A"},
            files=[("audio_files", ("audit.wav", path.read_bytes(), "audio/wav"))],
        )
        assert enrolled.status_code == 200, enrolled.text

        verified = client.post(
            "/v1/verify",
            data={"speaker_id": "AUDIT_A"},
            files={"audio_file": ("audit.wav", path.read_bytes(), "audio/wav")},
        )
        assert verified.status_code == 200, verified.text

        identified = client.post(
            "/v1/identify",
            files={"audio_file": ("audit.wav", path.read_bytes(), "audio/wav")},
        )
        assert identified.status_code == 200, identified.text

        processed = client.post(
            "/v1/process",
            files={"audio_file": ("audit.wav", path.read_bytes(), "audio/wav")},
        )
        assert processed.status_code == 200, processed.text

        trail = client.get("/v1/audit/decisions").json()["decisions"]
        by_operation = {item["operation"]: item for item in trail}
        verify_record = by_operation["verify"]
        assert verify_record["speakerId"] == "AUDIT_A"
        assert verify_record["decision"] == "ACCEPT"
        assert verify_record["score"] is not None
        assert verify_record["threshold"] is not None
        assert verify_record["subject"] == "audit.wav"
        assert verify_record["timestamp"]
        assert verify_record["requestId"]
        identify_record = by_operation["identify"]
        assert identify_record["speakerId"] == "AUDIT_A"
        assert identify_record["decision"] == "MATCH"
        process_record = by_operation["process"]
        assert process_record["modelKey"] == "fake_deterministic"
        # Newest first.
        assert trail[0]["timestamp"] >= trail[-1]["timestamp"]


def test_decision_audit_is_configurable_off(demo_config, tone_factory):
    demo_config = overlay_config(demo_config, api={"decision_audit": False})
    path = tone_factory("audit-off.wav", 300)
    app = create_app(demo_config)

    with TestClient(app) as client:
        enrolled = client.post(
            "/v1/enrollment",
            data={"speaker_id": "AUDIT_B"},
            files=[("audio_files", ("audit-off.wav", path.read_bytes(), "audio/wav"))],
        )
        assert enrolled.status_code == 200, enrolled.text
        verified = client.post(
            "/v1/verify",
            data={"speaker_id": "AUDIT_B"},
            files={"audio_file": ("audit-off.wav", path.read_bytes(), "audio/wav")},
        )
        assert verified.status_code == 200, verified.text
        assert client.get("/v1/audit/decisions").json()["decisions"] == []
