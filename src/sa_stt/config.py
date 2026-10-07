"""Configuration section owned by the speech-to-text engine.

The YAML keys under `stt:` in `config/*.yaml` are unchanged; only the owning
module moves, so the host layer can assemble `ApplicationConfig` from the engine
sections.
"""

from pathlib import Path
from typing import Literal

from pydantic import Field

from sa_core.config.models import StrictModel
from sa_core.utils.device import DevicePreference


class STTConfig(StrictModel):
    enabled: bool = False
    provider: Literal["faster_whisper", "wav2vec2", "noisy_whisper"] = "faster_whisper"
    model: str = "ogulcanakca/faster-whisper-small-tr"
    device: DevicePreference = "auto"
    compute_type: Literal["int8", "float16", "float32"] = "int8"
    output_directory: Path = Path("data/transcripts")
    # Decoding knobs, applied by the faster_whisper provider (the other
    # providers are Turkish-locked CTC/seq2seq models whose decoding is fixed
    # by the model itself).
    language: str = "tr"
    beam_size: int = Field(5, ge=1, le=20)
    condition_on_previous_text: bool = True
    # Transcript artifacts older than this many days are removed before each
    # run writes its own; transcripts carry call content, so retention is
    # bounded by default.
    retention_days: int = Field(30, ge=1)
