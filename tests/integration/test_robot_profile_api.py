from fastapi.testclient import TestClient

from speaker_recognition.api.app import create_app


def test_robot_profile_can_be_tagged_and_reserved_id_stays_robot(demo_config, tone_factory):
    audio = tone_factory("robot.wav", 440.0, duration=0.5)
    with TestClient(create_app(demo_config)) as client:
        enrolled = client.post(
            "/v1/enrollment",
            data={"speaker_id": "ROBOT", "display_name": "IVR", "mode": "existing"},
            files={"audio_files": (audio.name, audio.read_bytes(), "audio/wav")},
        )
        assert enrolled.status_code == 200, enrolled.text

        tagged = client.post("/v1/speakers/ROBOT/tag", json={"type": "ROBOT"})
        assert tagged.status_code == 200
        assert tagged.json()["speaker"]["speakerType"] == "ROBOT"

        invalid = client.post("/v1/speakers/ROBOT/tag", json={"type": "HUMAN"})
        assert invalid.status_code == 422
