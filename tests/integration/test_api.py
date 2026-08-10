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
            "/v1/identify", files={"audio_file": ("a.wav", path.read_bytes(), "audio/wav")}
        )
        assert response.status_code == 200, response.text
        assert response.json()["identity"] == "A"
        assert client.get("/v1/speakers").json()["speakers"][0]["externalId"] == "A"
        response = client.post(
            "/v1/process",
            files={"audio_file": ("a.wav", path.read_bytes(), "audio/wav")},
        )
        assert response.status_code == 200
        assert response.json()["processing"]["embeddingModel"] == "fake_deterministic"


def test_configuration_ui_and_validation(demo_config):
    app = create_app(demo_config)
    with TestClient(app) as client:
        response = client.get("/")
        assert response.status_code == 200
        assert "Ses dosyanızla ne yapmak istersiniz?" in response.text
        assert "Konuşmacı Kaydet" in response.text
        assert "Toplam konuşma 20 saniye–5 dakika" in response.text
        assert "Benzerlik puanı" in response.text
        assert "olasılık değildir" in response.text
        assert 'href="/ui/settings"' in response.text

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
