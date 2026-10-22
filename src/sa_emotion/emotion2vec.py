from collections.abc import Sequence
from pathlib import Path
from threading import Lock
from typing import Any

import numpy as np

from sa_core.exceptions import EmotionAnalysisError, ModelUnavailableError
from sa_core.utils.device import resolve_device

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


def _prepare_audio(audio: Any) -> np.ndarray:
    samples = np.asarray(audio, dtype=np.float32)
    if samples.ndim > 1:
        if samples.shape[0] <= 8 and samples.shape[0] < samples.shape[1]:
            samples = np.mean(samples, axis=0)
        else:
            samples = np.mean(samples, axis=-1)
    samples = samples.reshape(-1)
    if not samples.size or not np.all(np.isfinite(samples)):
        raise EmotionAnalysisError("Emotion2Vec received empty or invalid audio")
    return samples


class Emotion2VecEmotionAnalyzer(EmotionAnalyzer):
    def __init__(self, model_path: Path, device_preference: str, *, batch_size: int = 16):
        self.model_path = model_path
        self.device = resolve_device(device_preference)  # type: ignore[arg-type]
        self.batch_size = max(1, int(batch_size))
        self._model: Any = None
        self._load_lock = Lock()
        self._inference_lock = Lock()

    @property
    def model_key(self) -> str:
        return f"emotion2vec:{self.model_path.name}"

    def _load(self) -> Any:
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
        if sample_rate != 16_000:
            raise EmotionAnalysisError("Emotion2Vec requires 16 kHz audio")
        samples = _prepare_audio(audio)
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

    def predict_batch(
        self, audio_list: Sequence[np.ndarray], sample_rate: int
    ) -> list[dict[str, float]]:
        if not audio_list:
            return []
        if sample_rate != 16_000:
            raise EmotionAnalysisError("Emotion2Vec requires 16 kHz audio")
        samples_list: list[np.ndarray] = [_prepare_audio(item) for item in audio_list]
        model = self._load()
        outputs: list[dict[str, float]] = []
        for start in range(0, len(samples_list), self.batch_size):
            chunk = samples_list[start : start + self.batch_size]
            try:
                with self._inference_lock:
                    try:
                        result = model.generate(
                            input=chunk,
                            granularity="utterance",
                            extract_embedding=False,
                            batch_size=len(chunk),
                        )
                    except TypeError:
                        result = model.generate(
                            input=chunk,
                            granularity="utterance",
                            extract_embedding=False,
                        )
            except (EmotionAnalysisError, ModelUnavailableError):
                raise
            except Exception as exc:
                raise EmotionAnalysisError(f"Emotion2Vec inference failed: {exc}") from exc
            if not isinstance(result, list) or len(result) != len(chunk):
                raise EmotionAnalysisError("Emotion2Vec returned an unexpected payload")
            for entry in result:
                if not isinstance(entry, dict):
                    raise EmotionAnalysisError("Emotion2Vec returned an unexpected payload")
                outputs.append(normalize_scores(entry.get("labels", []), entry.get("scores", [])))
        return outputs
