"""Unknown data-source ids must answer 404 on every router.

The data-source router answered 404 for an unknown id while the analysis and
enrollment routers answered 422 for the identical condition.
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from sa_app.api.app import create_app


def test_unknown_source_id_is_404_across_routers(demo_config):
    with TestClient(create_app(demo_config)) as client:
        process = client.post(
            "/v1/data-sources/does-not-exist/process",
            json={"relativePath": "a.wav", "operation": "identify"},
        )
        enroll = client.post(
            "/v1/data-sources/does-not-exist/enroll",
            json={},
        )
        batch = client.post(
            "/v1/analysis/batch",
            json={
                "operation": "identify",
                "paths": ["a.wav"],
                "source": {"type": "data-source", "id": "does-not-exist"},
            },
        )
        audio = client.get(
            "/v1/data-sources/does-not-exist/audio",
            params={"path": "a.wav"},
        )

    assert process.status_code == 404
    assert enroll.status_code == 404
    assert batch.status_code == 404
    assert audio.status_code == 404
    assert process.json()["detail"] == "Data source is unavailable"
