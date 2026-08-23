from speaker_recognition.config.models import EmbeddingConfig
from speaker_recognition.utils.device import resolve_device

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

        return RedimNet2Embedder(models_dir, config.model, device)
    if config.provider == "campplus":
        from .campplus import CampPlusEmbedder

        return CampPlusEmbedder(models_dir, device)
    if config.provider == "ecapa":
        from .ecapa import EcapaEmbedder

        return EcapaEmbedder(models_dir, device)
    raise ValueError(f"Unsupported embedding provider: {config.provider}")
