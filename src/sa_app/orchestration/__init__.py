"""Service composition for the host layer.

This is where concrete backends are chosen: an engine configuration in,
ready-to-use engine services out. An engine package never builds its own
collaborators, which is what keeps `sa_emotion`, `sa_stt` and `sa_speaker` usable
on their own.
"""

from .emotion_factory import EmotionSettings, analyze_audio, create_emotion_service

__all__ = ["EmotionSettings", "analyze_audio", "create_emotion_service"]
