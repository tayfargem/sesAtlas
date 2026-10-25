from collections.abc import Sequence
from pathlib import Path

import numpy as np

from sa_core.utils.device import resolve_device
from sa_speaker.config import EmbeddingConfig, ScoreFusionConfig

from .base import SpeakerEmbedder
from .fake import DeterministicFakeEmbedder


class MultiModelEmbedder(SpeakerEmbedder):
    """Container holding multiple acoustic embedders for score fusion."""

    def __init__(self, embedders: dict[str, SpeakerEmbedder]):
        if not embedders:
            raise ValueError("MultiModelEmbedder requires at least one embedder")
        self.embedders = embedders
        self._primary = next(iter(embedders.values()))
        self._model_key = f"fusion_{'_'.join(embedders.keys())}"

    @property
    def model_key(self) -> str:
        return self._model_key

    @property
    def dimension(self) -> int:
        return self._primary.dimension

    def embed(self, audio: np.ndarray, sample_rate: int) -> np.ndarray:
        return self._primary.embed(audio, sample_rate)

    def embed_batch(self, audio: Sequence[np.ndarray], sample_rate: int) -> np.ndarray:
        if hasattr(self._primary, "embed_batch"):
            return self._primary.embed_batch(audio, sample_rate)
        return np.stack([self._primary.embed(item, sample_rate) for item in audio])

    def embed_all(self, audio: np.ndarray, sample_rate: int) -> dict[str, np.ndarray]:
        return {name: emb.embed(audio, sample_rate) for name, emb in self.embedders.items()}

    def embed_batch_all(
        self, audio: Sequence[np.ndarray], sample_rate: int
    ) -> dict[str, np.ndarray]:
        result = {}
        for name, emb in self.embedders.items():
            if hasattr(emb, "embed_batch"):
                result[name] = np.asarray(emb.embed_batch(audio, sample_rate), dtype=np.float32)
            else:
                result[name] = np.stack([emb.embed(item, sample_rate) for item in audio])
        return result


def create_embedder_for_model(
    model_name: str, config: EmbeddingConfig, models_dir: Path | None = None
) -> SpeakerEmbedder:
    """Create an individual embedder for a single model name."""
    if model_name == "fake" or model_name.startswith("fake"):
        return DeterministicFakeEmbedder(model_key=model_name)
    if models_dir is None:
        raise ValueError("models_dir is required for real embedding providers")
    device = resolve_device(config.device)
    if model_name == "redimnet2":
        from .redimnet2 import RedimNet2Embedder

        variant = config.model if config.provider == "redimnet2" else "b2"
        return RedimNet2Embedder(models_dir, variant, device, batch_size=config.batch_size)
    if model_name == "campplus":
        from .campplus import CampPlusEmbedder

        variant = config.model if config.provider == "campplus" else "campplus_cn_common"
        return CampPlusEmbedder(models_dir, device, model=variant, batch_size=config.batch_size)
    if model_name == "ecapa":
        from .ecapa import EcapaEmbedder

        variant = (
            config.model if config.provider == "ecapa" else "speechbrain/spkrec-ecapa-voxceleb"
        )
        return EcapaEmbedder(models_dir, device, model=variant, batch_size=config.batch_size)
    raise ValueError(f"Unsupported model for embedder: {model_name!r}")


def create_embedder(
    config: EmbeddingConfig,
    models_dir: Path | None = None,
    fusion_config: ScoreFusionConfig | None = None,
) -> SpeakerEmbedder:
    if config.provider == "fake":
        return DeterministicFakeEmbedder()
    if config.provider == "fusion":
        models = fusion_config.models if fusion_config else ["campplus", "redimnet2"]
        embedders = {m: create_embedder_for_model(m, config, models_dir) for m in models}
        return MultiModelEmbedder(embedders)
    return create_embedder_for_model(config.provider, config, models_dir)
