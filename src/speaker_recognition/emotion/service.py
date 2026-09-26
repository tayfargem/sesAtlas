"""Compatibility shim: this module now lives in :mod:`sa_emotion.service`."""

from sa_emotion.service import (
    SENTIMENT_GROUPS,
    AudioPreprocessor,
    AudioStream,
    EmotionAnalysisService,
    SpeakerDiarizer,
    SpeechSegment,
    VoiceActivityDetector,
    load_audio,
    summarize_scores,
    window_bounds,
)

__all__ = [
    "AudioPreprocessor",
    "AudioStream",
    "EmotionAnalysisService",
    "SENTIMENT_GROUPS",
    "SpeakerDiarizer",
    "SpeechSegment",
    "VoiceActivityDetector",
    "load_audio",
    "summarize_scores",
    "window_bounds",
]
