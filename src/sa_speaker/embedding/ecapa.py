from collections.abc import Sequence
from pathlib import Path
from typing import Final

import numpy as np

from sa_core.exceptions import InvalidAudioError, ModelUnavailableError
from sa_core.utils.model_manifest import verify_model_cache
from sa_core.utils.normalization import normalize_l2

from .base import SpeakerEmbedder

#: The ECAPA variant used when ``embedding.model`` says nothing, paired with the
#: folder ``scripts/download_models.py`` creates for it.
DEFAULT_ECAPA_MODEL: Final = "speechbrain_voxceleb"

#: Configured ``embedding.model`` value -> (variant name, savedir under
#: ``models/ecapa``). As with CAM++, the variant name is what goes into
#: ``model_key`` so two checkpoints cannot share one key.
_ECAPA_SNAPSHOTS: Final[dict[str, tuple[str, str]]] = {
    DEFAULT_ECAPA_MODEL: (DEFAULT_ECAPA_MODEL, "speechbrain-spkrec-ecapa-voxceleb"),
    "speechbrain-spkrec-ecapa-voxceleb": (
        DEFAULT_ECAPA_MODEL,
        "speechbrain-spkrec-ecapa-voxceleb",
    ),
}


class EcapaEmbedder(SpeakerEmbedder):
    def __init__(self, models_dir: Path, device: str = "cpu", *, model: str | None = None):
        selected = (model or DEFAULT_ECAPA_MODEL).strip()
        resolved = _ECAPA_SNAPSHOTS.get(selected)
        if resolved is None:
            raise ModelUnavailableError(
                f"Unknown ecapa model {selected!r}. Known values: "
                f"{sorted(_ECAPA_SNAPSHOTS)}. "
                "Run: python scripts/download_models.py ecapa"
            )
        self._variant, savedir_name = resolved
        self.models_dir = models_dir
        self.savedir = models_dir / "ecapa" / savedir_name
        self.device = device
        self._classifier = None
        self._dimension: int | None = None

    @property
    def model_key(self) -> str:
        return f"ecapa_{self._variant}"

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
        savedir = self.savedir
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
        audio_array = np.asarray(audio, dtype=np.float32)
        if audio_array.size < 400:
            raise InvalidAudioError(
                "Audio duration is too short for ECAPA embedding extraction (minimum 400 samples)"
            )
        import torch

        classifier = self._load()
        waveform = torch.from_numpy(audio_array).unsqueeze(0)
        with torch.inference_mode():
            output = classifier.encode_batch(waveform)
        vector = normalize_l2(output.detach().cpu().numpy().reshape(-1))
        self._dimension = vector.size
        return vector

    def embed_batch(self, audio: Sequence[np.ndarray], sample_rate: int) -> np.ndarray:
        if not audio:
            return np.empty((0, self.dimension), dtype=np.float32)
        if sample_rate != 16000:
            raise ValueError("ECAPA expects preprocessed 16 kHz audio")
        audio_arrays = [np.asarray(item, dtype=np.float32) for item in audio]
        for arr in audio_arrays:
            if arr.size < 400:
                raise InvalidAudioError(
                    "Audio duration is too short for ECAPA embedding extraction"
                )
        lengths = {arr.shape for arr in audio_arrays}
        if len(lengths) == 1 and audio_arrays[0].ndim == 1:
            classifier = self._load()
            import torch

            from sa_core.utils.normalization import normalize_l2_batch

            stacked = np.stack(audio_arrays)
            waveform = torch.from_numpy(stacked)
            with torch.inference_mode():
                output = classifier.encode_batch(waveform)
            embeddings = normalize_l2_batch(output.detach().cpu().numpy().reshape(len(audio), -1))
            self._dimension = embeddings.shape[1]
            return embeddings
        return super().embed_batch(audio, sample_rate)

    @property
    def dimension(self) -> int:
        if self._dimension is None:
            self.embed(np.zeros(16000, dtype=np.float32) + 1e-4, 16000)
        assert self._dimension is not None
        return self._dimension
