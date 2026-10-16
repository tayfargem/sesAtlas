from sa_core.utils.device import resolve_device
from sa_speaker.config import EmbeddingConfig

from .base import SpeakerEmbedder
from .fake import DeterministicFakeEmbedder


def create_embedder(config: EmbeddingConfig, models_dir=None) -> SpeakerEmbedder:
    if config.provider == "fake":
        return DeterministicFakeEmbedder()
    if models_dir is None:
        raise ValueError("models_dir is required for real embedding providers")
    device = resolve_device(config.device)
    if config.provider == "redimnet2":
        from .redimnet2 import RedimNet2Embedder

        return RedimNet2Embedder(models_dir, config.model, device, batch_size=config.batch_size)
    if config.provider == "campplus":
        from .campplus import CampPlusEmbedder

        return CampPlusEmbedder(
            models_dir, device, model=config.model, batch_size=config.batch_size
        )
    if config.provider == "ecapa":
        from .ecapa import EcapaEmbedder

        return EcapaEmbedder(models_dir, device, model=config.model, batch_size=config.batch_size)
    raise ValueError(f"Unsupported embedding provider: {config.provider}")
