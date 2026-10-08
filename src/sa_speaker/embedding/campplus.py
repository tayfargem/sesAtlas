from collections.abc import Sequence
from pathlib import Path
from typing import Final

import numpy as np

from sa_core.exceptions import InvalidAudioError, ModelUnavailableError
from sa_core.utils.model_manifest import verify_model_cache
from sa_core.utils.normalization import normalize_l2

from .base import SpeakerEmbedder

#: The CAM++ variant used when ``embedding.model`` says nothing, paired with the
#: snapshot folder ``scripts/download_models.py`` creates for it.
DEFAULT_CAMPLUS_MODEL: Final = "3dspeaker_16k"

#: Configured ``embedding.model`` value -> (variant name, snapshot folder). The
#: variant name is what goes into ``model_key``, so two different snapshots can
#: never be stored under one key. ``campplus_cn_common`` is the name shipped
#: configurations carried while this knob was ignored; it meant this snapshot, so
#: it resolves here rather than becoming a startup failure for an existing install.
_CAMPLUS_SNAPSHOTS: Final[dict[str, tuple[str, str]]] = {
    DEFAULT_CAMPLUS_MODEL: (DEFAULT_CAMPLUS_MODEL, "iic-speech_campplus_sv_zh-cn_16k-common"),
    "campplus_cn_common": (
        DEFAULT_CAMPLUS_MODEL,
        "iic-speech_campplus_sv_zh-cn_16k-common",
    ),
    "iic-speech_campplus_sv_zh-cn_16k-common": (
        DEFAULT_CAMPLUS_MODEL,
        "iic-speech_campplus_sv_zh-cn_16k-common",
    ),
}


class CampPlusEmbedder(SpeakerEmbedder):
    """Adapter around the official ModelScope 3D-Speaker inference pipeline."""

    def __init__(self, models_dir: Path, device: str = "cpu", *, model: str | None = None):
        selected = (model or DEFAULT_CAMPLUS_MODEL).strip()
        resolved = _CAMPLUS_SNAPSHOTS.get(selected)
        if resolved is None:
            raise ModelUnavailableError(
                f"Unknown campplus model {selected!r}. Known values: "
                f"{sorted(_CAMPLUS_SNAPSHOTS)}. "
                "Run: python scripts/download_models.py campplus"
            )
        self._variant, snapshot = resolved
        self.model_dir = models_dir / "campplus" / snapshot
        self.device = device
        self._pipeline = None
        self._dimension: int | None = None

    @property
    def model_key(self) -> str:
        return f"campplus_{self._variant}"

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
        audio_array = np.asarray(audio, dtype=np.float32)
        if audio_array.size < 400:
            raise InvalidAudioError(
                "Audio duration is too short for CAM++ embedding extraction (minimum 400 samples)"
            )
        inference = self._load()
        try:
            result = inference(
                [audio_array],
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

    def embed_batch(self, audio: Sequence[np.ndarray], sample_rate: int) -> np.ndarray:
        if not audio:
            return np.empty((0, self.dimension), dtype=np.float32)
        if sample_rate != 16000:
            raise ValueError("CAM++ expects preprocessed 16 kHz audio")
        audio_arrays = [np.asarray(item, dtype=np.float32) for item in audio]
        for arr in audio_arrays:
            if arr.size < 400:
                raise InvalidAudioError(
                    "Audio duration is too short for CAM++ embedding extraction"
                )
        inference = self._load()
        from sa_core.utils.normalization import normalize_l2_batch

        try:
            result = inference(
                audio_arrays,
                output_emb=True,
            )
            raw = result.get("embs")
            if raw is None:
                raise KeyError(f"embedding output not found; available keys: {sorted(result)}")
        except Exception as exc:
            raise ModelUnavailableError(f"CAM++ embedding inference failed: {exc}") from exc
        embeddings = normalize_l2_batch(np.asarray(raw, dtype=np.float32).reshape(len(audio), -1))
        self._dimension = embeddings.shape[1]
        return embeddings

    @property
    def dimension(self) -> int:
        if self._dimension is None:
            self.embed(np.zeros(16000, dtype=np.float32) + 1e-4, 16000)
        assert self._dimension is not None
        return self._dimension
