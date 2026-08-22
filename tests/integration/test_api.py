import numpy as np
from fastapi.testclient import TestClient

from speaker_recognition.api.app import create_app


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


def test_configuration_ui_and_validation(demo_config):
    app = create_app(demo_config)
    with TestClient(app) as client:
        response = client.get("/")
        assert response.status_code == 200
        assert "Ses dosyanızla ne yapmak istersiniz?" in response.text
        assert "Konuşmacı Kaydet" in response.text
        assert "Toplu Kayıt" in response.text
        assert "Kullanıcı klasörleri" in response.text
        assert "Toplam konuşma 20 saniye–5 dakika" in response.text
        assert "Benzerlik puanı" in response.text
        assert "olasılık değildir" in response.text
        assert 'href="/ui/settings"' in response.text
        assert 'href="/ui/architecture"' in response.text
        assert 'href="/ui/dashboard"' in response.text
        assert 'href="/ui/theme.css"' in response.text
        assert 'src="/ui/theme.js"' in response.text
        assert client.get("/ui/theme.css").headers["content-type"].startswith("text/css")
        assert "prefers-color-scheme" in client.get("/ui/theme.js").text

        response = client.get("/ui/architecture")
        assert response.status_code == 200
        assert "Sistem Mimarisi" in response.text
        assert "8 kHz" in response.text

        response = client.get("/ui/dashboard")
        assert response.status_code == 200
        assert "Benchmark Dashboard" in response.text
        assert client.get("/v1/benchmarks").json()["runs"] == []
        assert "Yeni kimlik tanıma testi" in response.text

        response = client.get("/ui/data")
        assert response.status_code == 200
        assert "Veri Kaynakları" in response.text

        response = client.get("/ui/settings")
        assert response.status_code == 200
        assert "Model ve ses işleme yapılandırmasını yönetin." in response.text

        response = client.get("/v1/config")
        assert response.status_code == 200
        payload = response.json()["config"]
        assert payload["embedding"]["provider"] == "fake"

        response = client.post("/v1/config/validate", json=payload)
        assert response.status_code == 200
        assert response.json()["status"] == "VALID"

        payload["diarization"]["min_speakers"] = 5
        payload["diarization"]["max_speakers"] = 2
        response = client.post("/v1/config/validate", json=payload)
        assert response.status_code == 422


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
        assert (tmp_path / "config" / "application-gui.yaml").is_file()


def test_builtin_benchmark_baseline_is_ready_and_feasible(demo_config):
    app = create_app(demo_config)
    with TestClient(app) as client:
        datasets = client.get("/v1/benchmark-datasets").json()["datasets"]
        assert datasets[0]["path"] == "__builtin_smoke__"
        assert datasets[0]["ready"] is True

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
        assert len(client.get("/v1/benchmarks").json()["runs"]) == 1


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
