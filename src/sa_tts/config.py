"""Configuration section owned by the speech-synthesis engine.

The field set and defaults mirror the typed contract in `docs/plans/tts.md` §4
so the shipped `tts:` block is already the one the implementation will use.
Shipped profiles keep `tts.enabled: false`; nothing reads this section until the
TTS feature phase lands.
"""

from pathlib import Path
from typing import Literal

from pydantic import Field

from sa_core.config.models import StrictModel
from sa_core.utils.device import DevicePreference


class TTSConfig(StrictModel):
    enabled: bool = False
    provider: Literal["antalia"] = "antalia"
    model: str = "cloud0day3/antalia-1"
    model_revision: str = "main"
    vocoder_model: str = "nvidia/bigvgan_v2_24khz_100band_256x"
    vocoder_revision: str = "main"
    runtime_directory: Path = Path(".venv-tts")
    device: DevicePreference = "auto"
    output_directory: Path = Path("data/speech")
    max_characters: int = Field(2000, gt=0)
    timeout_seconds: float = Field(900.0, gt=0)
