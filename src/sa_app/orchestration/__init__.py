"""Service composition for the host layer.

This is where concrete backends are chosen: an engine configuration in,
ready-to-use engine services out. An engine package never builds its own
collaborators, which is what keeps `sa_emotion`, `sa_stt` and `sa_speaker` usable
on their own.

`create_services` is the application composition root: it builds the speaker
engine and adds emotion analysis and speech-to-text on top of it. Everything
else here wires a single engine.
"""

from .emotion_factory import EmotionSettings, analyze_audio, create_emotion_service
from .services import ApplicationServices, create_services

__all__ = [
    "ApplicationServices",
    "EmotionSettings",
    "analyze_audio",
    "create_emotion_service",
    "create_services",
]
