from pathlib import Path

import numpy as np

from speaker_recognition.exceptions import ModelUnavailableError
from speaker_recognition.utils.model_manifest import verify_model_cache
from speaker_recognition.utils.normalization import normalize_l2

from .base import SpeakerEmbedder


class EcapaEmbedder(SpeakerEmbedder):
    def __init__(self, models_dir: Path, device: str = "cpu"):
        self.models_dir = models_dir
        self.device = device
        self._classifier = None
        self._dimension: int | None = None

    @property
    def model_key(self) -> str:
        return "ecapa_speechbrain_voxceleb"

    def _load(self):
        if self._classifier is not None:
            return self._classifier
        try:
            from speechbrain.inference.classifiers import EncoderClassifier
            from speechbrain.utils.fetching import FetchConfig, LocalStrategy
        except ImportError as exc:
            raise ModelUnavailableError(
                "ECAPA is selected but SpeechBrain is unavailable. Install the 'ecapa' extra."
            ) from exc
        savedir = self.models_dir / "ecapa" / "speechbrain-spkrec-ecapa-voxceleb"
        verify_model_cache(self.models_dir, "ecapa")
        if not (savedir / "hyperparams.yaml").is_file():
            raise ModelUnavailableError(
                f"ECAPA weights are missing at {savedir}. "
                "Run: python scripts/download_models.py ecapa"
            )
        try:
            resolved = savedir.resolve()
            self._classifier = EncoderClassifier.from_hparams(
                source=str(resolved),
                savedir=str(resolved / ".speechbrain-runtime"),
                overrides={"pretrained_path": str(resolved)},
                local_strategy=LocalStrategy.COPY,
                fetch_config=FetchConfig(allow_network=False),
                run_opts={"device": self.device},
            )
        except Exception as exc:
            raise ModelUnavailableError(f"Unable to load ECAPA: {exc}") from exc
        return self._classifier

    def embed(self, audio: np.ndarray, sample_rate: int) -> np.ndarray:
        if sample_rate != 16000:
            raise ValueError("ECAPA expects preprocessed 16 kHz audio")
        import torch

        classifier = self._load()
        waveform = torch.from_numpy(np.asarray(audio, dtype=np.float32)).unsqueeze(0)
        with torch.inference_mode():
            output = classifier.encode_batch(waveform)
        vector = normalize_l2(output.detach().cpu().numpy().reshape(-1))
        self._dimension = vector.size
        return vector

    @property
    def dimension(self) -> int:
        if self._dimension is None:
            self.embed(np.zeros(16000, dtype=np.float32) + 1e-4, 16000)
        assert self._dimension is not None
        return self._dimension
