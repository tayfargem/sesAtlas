"""Configuration section owned by the speech-to-text engine.

The YAML keys under `stt:` in `config/*.yaml` are unchanged; only the owning
module moves, so the host layer can assemble `ApplicationConfig` from the engine
sections.
"""

from pathlib import Path
from typing import Literal

from sa_core.config.models import StrictModel
from sa_core.utils.device import DevicePreference


class STTConfig(StrictModel):
    enabled: bool = False
    provider: Literal["faster_whisper", "wav2vec2", "noisy_whisper"] = "faster_whisper"
    model: str = "ogulcanakca/faster-whisper-small-tr"
    device: DevicePreference = "auto"
    compute_type: Literal["int8", "float16", "float32"] = "int8"
    output_directory: Path = Path("data/transcripts")
