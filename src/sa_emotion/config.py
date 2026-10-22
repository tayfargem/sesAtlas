"""Configuration section owned by the speech-emotion engine.

The YAML keys under `emotion:` in `config/*.yaml` are unchanged; only the
owning module moves, so the host layer can assemble `ApplicationConfig` from
the engine sections.
"""

from typing import Literal

from pydantic import Field, model_validator

from sa_core.config.models import StrictModel
from sa_core.utils.device import DevicePreference


class EmotionConfig(StrictModel):
    enabled: bool = True
    provider: Literal["emotion2vec", "fake"] = "emotion2vec"
    model: Literal["emotion2vec_plus_base", "emotion2vec_plus_large"] = "emotion2vec_plus_base"
    device: DevicePreference = "auto"
    window_seconds: float = Field(10.0, gt=0)
    hop_seconds: float = Field(5.0, gt=0)
    min_speech_seconds: float = Field(1.0, gt=0)
    confidence_threshold: float = Field(0.0, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def validate_windowing(self) -> "EmotionConfig":
        if self.hop_seconds > self.window_seconds:
            raise ValueError("emotion.hop_seconds cannot exceed emotion.window_seconds")
        if self.min_speech_seconds > self.window_seconds:
            raise ValueError("emotion.min_speech_seconds cannot exceed emotion.window_seconds")
        return self
