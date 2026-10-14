"""Default CSV destination of ``POST /v1/enrollment/gsm-analyze``.

The server-chosen default must live under ``paths.reports`` (not the process
CWD) and be unique per run, so concurrent analyses never overwrite each other.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import soundfile as sf
from fastapi.testclient import TestClient

from sa_app.api.app import create_app


def test_gsm_analyze_default_csv_is_unique_under_paths_reports(demo_config, tmp_path):
    phone = tmp_path / "gsm" / "05550001122"
    phone.mkdir(parents=True)
    time = np.arange(8_000, dtype=np.float32) / 16_000
    stereo = np.column_stack(
        (0.4 * np.sin(2 * np.pi * 190 * time), 0.4 * np.sin(2 * np.pi * 730 * time))
    ).astype(np.float32)
    sf.write(phone / "2026-01-01_10-00-00_gelen_1_1.wav", stereo, 16_000)

    with TestClient(create_app(demo_config)) as client:
        first_response = client.post(
            "/v1/enrollment/gsm-analyze", json={"directory": str(tmp_path / "gsm")}
        )
        assert first_response.status_code == 200
        first = Path(first_response.json()["csvOutput"])
        assert first.is_relative_to(demo_config.paths.reports)
        assert first.is_file()

        second_response = client.post(
            "/v1/enrollment/gsm-analyze", json={"directory": str(tmp_path / "gsm")}
        )
        assert second_response.status_code == 200
        second = Path(second_response.json()["csvOutput"])
        assert second.is_file()
        assert second != first
