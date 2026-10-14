"""Configuration section owned by the speech-synthesis engine.

The field set and defaults mirror the typed contract in the engine document
`docs/engines/text-to-speech.md`. The backend is `antalia-mini` (Antalia-2 Mini),
an optional, Apache-2.0 Turkish TTS package loaded lazily behind the shared
supervised inference executor.
Shipped profiles keep `tts.enabled: false`; nothing reads this section until the
feature is enabled.
"""

from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator

from sa_core.config.models import StrictModel
from sa_core.utils.device import DevicePreference

#: Sample rates the bundled vocoder can emit (48000 is native; the others are
#: resampled by the package).
SUPPORTED_SAMPLE_RATES: tuple[int, ...] = (48000, 24000, 16000, 8000)


class TTSConfig(StrictModel):
    enabled: bool = False
    provider: Literal["antalia_mini"] = "antalia_mini"
    # Reviewed model identity, pinned to an immutable Hub revision so the
    # published weights cannot move under the application.
    model: str = "cloud0day3/antalia-mini"
    model_revision: str = "8a79528770af2ed5cb6d3b9ac1248d370429f272"
    # Optional local release directory (config.json + safetensors). When set it
    # is passed to the package as the model path, making synthesis fully offline.
    model_directory: Path | None = None
    variant: Literal["fp32", "fp16"] = "fp32"
    sample_rate: int = 48000
    device: DevicePreference = "auto"
    output_directory: Path = Path("data/speech")
    max_characters: int = Field(2000, gt=0)
    # Flow-matching steps: the release trains 1/2/4/8; lower is faster.
    steps: int = Field(8, ge=1, le=8)
    cfg: float = Field(2.0, gt=0)
    speed: float = Field(0.95, gt=0)
    # None draws and reports a random seed; a fixed value makes output
    # reproducible for a given revision, variant and settings.
    seed: int | None = None
    eq: bool = True
    # Speech artifacts older than this many days are removed before each run
    # writes its own, mirroring STT retention.
    retention_days: int = Field(30, ge=1)
    timeout_seconds: float = Field(900.0, gt=0)

    @field_validator("sample_rate")
    @classmethod
    def validate_sample_rate(cls, value: int) -> int:
        if value not in SUPPORTED_SAMPLE_RATES:
            raise ValueError(f"tts.sample_rate must be one of {SUPPORTED_SAMPLE_RATES}")
        return value
