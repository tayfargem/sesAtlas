"""Acoustic emotion and sentiment analysis engine.

`sa_emotion` owns window-based emotion scoring and the derived sentiment
aggregation, plus the `emotion` configuration section. It builds on `sa_core`
and imports no other engine, so it runs with only numpy and soundfile
installed; the Emotion2Vec runtime (torch, funasr) is imported inside the
analyzer constructor that needs it.

Voice activity detection and speaker diarization are **optional injected
collaborators**: the service depends only on the `VoiceActivityDetector` and
`SpeakerDiarizer` interfaces in `sa_core`, and plain numpy windowing works with
neither supplied. Constructing a concrete backend (`create_vad`,
`create_diarizer`) is the host layer's job — see `sa_app.orchestration`.
"""

from .base import EMOTION_LABELS, EmotionAnalyzer
from .config import EmotionConfig
from .emotion2vec import Emotion2VecEmotionAnalyzer, normalize_emotion_label, normalize_scores
from .fake import DeterministicFakeEmotionAnalyzer
from .service import SENTIMENT_GROUPS, EmotionAnalysisService, summarize_scores, window_bounds
from .types import (
    EmotionAnalysisResult,
    EmotionSummary,
    EmotionTrackResult,
    EmotionWindowResult,
)

__all__ = [
    "EMOTION_LABELS",
    "SENTIMENT_GROUPS",
    "DeterministicFakeEmotionAnalyzer",
    "Emotion2VecEmotionAnalyzer",
    "EmotionAnalysisResult",
    "EmotionAnalysisService",
    "EmotionAnalyzer",
    "EmotionConfig",
    "EmotionSummary",
    "EmotionTrackResult",
    "EmotionWindowResult",
    "normalize_emotion_label",
    "normalize_scores",
    "summarize_scores",
    "window_bounds",
]
