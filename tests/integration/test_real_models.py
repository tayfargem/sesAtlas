from pathlib import Path

import numpy as np
import pytest

from sa_speaker.config import EmbeddingConfig
from sa_speaker.embedding import create_embedder


@pytest.mark.integration
@pytest.mark.parametrize(
    ("provider", "model"),
    [
        ("redimnet2", "b2"),
        ("campplus", "3dspeaker_16k"),
        ("ecapa", "speechbrain_voxceleb"),
    ],
)
def test_real_embedding_provider_if_weights_exist(provider, model):
    models = Path("models")
    if not models.exists():
        pytest.skip("Model cache is not available")
    embedder = create_embedder(EmbeddingConfig(provider=provider, model=model), models)
    vector = embedder.embed(
        np.random.default_rng(1).normal(0, 0.01, 32000).astype(np.float32), 16000
    )
    assert vector.size == embedder.dimension
    np.testing.assert_allclose(np.linalg.norm(vector), 1.0, atol=1e-5)
