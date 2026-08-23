from pathlib import Path

import numpy as np

from speaker_recognition.exceptions import ModelUnavailableError
from speaker_recognition.utils.model_manifest import verify_model_cache
from speaker_recognition.utils.normalization import normalize_l2

from .base import SpeakerEmbedder


class CampPlusEmbedder(SpeakerEmbedder):
    """Adapter around the official ModelScope 3D-Speaker inference pipeline."""

    def __init__(self, models_dir: Path, device: str = "cpu"):
        self.model_dir = models_dir / "campplus" / "iic-speech_campplus_sv_zh-cn_16k-common"
        self.device = device
        self._pipeline = None
        self._dimension: int | None = None

    @property
    def model_key(self) -> str:
        return "campplus_3dspeaker_16k"

    def _load(self):
        if self._pipeline is not None:
            return self._pipeline
        try:
            from modelscope.pipelines import pipeline
            from modelscope.utils.constant import Tasks
        except ImportError as exc:
            raise ModelUnavailableError(
                "CAM++ is selected but ModelScope is unavailable. Install the 'campplus' extra."
            ) from exc
        if not self.model_dir.is_dir():
            raise ModelUnavailableError(
                f"CAM++ weights are missing at {self.model_dir}. "
                "Run: python scripts/download_models.py campplus"
            )
        verify_model_cache(self.model_dir.parents[1], "campplus")
        try:
            self._pipeline = pipeline(
                task=Tasks.speaker_verification,
                model=str(self.model_dir),
                device=self.device,
            )
        except Exception as exc:
            raise ModelUnavailableError(f"Unable to load CAM++: {exc}") from exc
        return self._pipeline

    def embed(self, audio: np.ndarray, sample_rate: int) -> np.ndarray:
        if sample_rate != 16000:
            raise ValueError("CAM++ expects preprocessed 16 kHz audio")
        inference = self._load()
        try:
            result = inference(
                [np.asarray(audio, dtype=np.float32)],
                output_emb=True,
            )
            raw = result.get("embs")
            if raw is None:
                raise KeyError(f"embedding output not found; available keys: {sorted(result)}")
        except Exception as exc:
            raise ModelUnavailableError(f"CAM++ embedding inference failed: {exc}") from exc
        vector = normalize_l2(np.asarray(raw, dtype=np.float32).reshape(-1))
        self._dimension = vector.size
        return vector

    @property
    def dimension(self) -> int:
        if self._dimension is None:
            self.embed(np.zeros(16000, dtype=np.float32) + 1e-4, 16000)
        assert self._dimension is not None
        return self._dimension
