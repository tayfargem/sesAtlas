from pathlib import Path
from threading import Lock
from typing import Any

import numpy as np

from speaker_recognition.exceptions import EmotionAnalysisError, ModelUnavailableError
from speaker_recognition.utils.device import resolve_device

from .base import EMOTION_LABELS, EmotionAnalyzer

_LABEL_ALIASES = {
    "anger": "angry",
    "angry": "angry",
    "disgust": "disgusted",
    "disgusted": "disgusted",
    "fear": "fearful",
    "fearful": "fearful",
    "happiness": "happy",
    "happy": "happy",
    "neutral": "neutral",
    "other": "other",
    "sad": "sad",
    "sadness": "sad",
    "surprise": "surprised",
    "surprised": "surprised",
    "unknown": "unknown",
}


def normalize_emotion_label(value: Any) -> str:
    text = str(value or "").strip().lower()
    if "/" in text:
        text = text.rsplit("/", 1)[-1].strip()
    text = text.replace("emotion", "").strip(" _-")
    return _LABEL_ALIASES.get(text, "unknown")


def normalize_scores(labels: list[Any], scores: list[Any]) -> dict[str, float]:
    if len(labels) != len(scores) or not labels:
        raise EmotionAnalysisError("Emotion2Vec returned mismatched labels and scores")
    output = dict.fromkeys(EMOTION_LABELS, 0.0)
    for label, raw_score in zip(labels, scores, strict=True):
        try:
            score = float(raw_score)
        except (TypeError, ValueError) as exc:
            raise EmotionAnalysisError("Emotion2Vec returned a non-numeric score") from exc
        if not np.isfinite(score) or score < 0:
            raise EmotionAnalysisError("Emotion2Vec returned an invalid score")
        output[normalize_emotion_label(label)] += score
    total = sum(output.values())
    if total <= 0:
        raise EmotionAnalysisError("Emotion2Vec returned no usable confidence scores")
    return {label: float(output[label] / total) for label in EMOTION_LABELS}


class Emotion2VecEmotionAnalyzer(EmotionAnalyzer):
    def __init__(self, model_path: Path, device_preference: str):
        self.model_path = model_path
        self.device = resolve_device(device_preference)  # type: ignore[arg-type]
        self._model = None
        self._load_lock = Lock()
        self._inference_lock = Lock()

    @property
    def model_key(self) -> str:
        return f"emotion2vec:{self.model_path.name}"

    def _load(self):
        if self._model is not None:
            return self._model
        with self._load_lock:
            if self._model is not None:
                return self._model
            if not self.model_path.is_dir():
                raise ModelUnavailableError(
                    f"Emotion2Vec model is missing at {self.model_path}. "
                    f"Run: python scripts/download_models.py {self.model_path.name}"
                )
            try:
                from funasr import AutoModel
            except ImportError as exc:
                raise ModelUnavailableError(
                    "FunASR is not installed. Install the optional SER dependencies with: "
                    "python -m pip install -e '.[ser]'"
                ) from exc
            try:
                self._model = AutoModel(
                    model=str(self.model_path),
                    device=self.device,
                    disable_update=True,
                )
            except Exception as exc:
                raise ModelUnavailableError(f"Could not load Emotion2Vec: {exc}") from exc
        return self._model

    def warm_up(self) -> None:
        self._load()

    def predict(self, audio: np.ndarray, sample_rate: int) -> dict[str, float]:
        samples = np.asarray(audio, dtype=np.float32).reshape(-1)
        if sample_rate != 16_000:
            raise EmotionAnalysisError("Emotion2Vec requires 16 kHz audio")
        if not samples.size or not np.all(np.isfinite(samples)):
            raise EmotionAnalysisError("Emotion2Vec received empty or invalid audio")
        try:
            with self._inference_lock:
                result = self._load().generate(
                    input=samples,
                    granularity="utterance",
                    extract_embedding=False,
                )
        except (EmotionAnalysisError, ModelUnavailableError):
            raise
        except Exception as exc:
            raise EmotionAnalysisError(f"Emotion2Vec inference failed: {exc}") from exc
        if not isinstance(result, list) or not result or not isinstance(result[0], dict):
            raise EmotionAnalysisError("Emotion2Vec returned an unexpected payload")
        return normalize_scores(result[0].get("labels", []), result[0].get("scores", []))
