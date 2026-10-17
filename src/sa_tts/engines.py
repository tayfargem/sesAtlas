from pathlib import Path
from threading import Lock
from time import perf_counter
from typing import Any

from sa_core.exceptions import ModelUnavailableError, SynthesisError
from sa_core.utils.device import DevicePreference, resolve_device
from sa_core.utils.model_manifest import verify_model_cache

from .base import SynthesisResult, TurkishTTSEngine


class AntaliaMiniEngine(TurkishTTSEngine):
    """Antalia-2 Mini (``antalia-mini``) adapter.

    The heavy runtime is imported and the model loaded lazily on the first
    ``synthesize`` call (under a lock), so importing ``sa_tts`` and building the
    application work with the backend absent and a worker that never
    synthesizes never pays the model load. The model is tiny and CPU-capable,
    but it still runs inside the shared supervised inference child, never in
    the API process.
    """

    def __init__(
        self,
        model_id: str,
        revision: str,
        *,
        model_directory: Path | None = None,
        variant: str = "fp32",
        sample_rate: int = 48000,
        device_preference: DevicePreference = "auto",
        steps: int = 8,
        cfg: float = 2.0,
        speed: float = 0.95,
        seed: int | None = None,
        eq: bool = True,
    ):
        self.model_name = model_id
        self.model_revision = revision
        self._model_directory = model_directory
        self._device_preference = device_preference
        self.variant = variant
        self.sample_rate = sample_rate
        self.steps = steps
        self.cfg = cfg
        self.speed = speed
        self.seed = seed
        self.eq = eq
        self._model: Any = None
        self._load_lock = Lock()

    def _load(self) -> Any:
        if self._model is not None:
            return self._model
        with self._load_lock:
            if self._model is not None:
                return self._model
            try:
                from antalia_mini import Antalia
            except ImportError as exc:
                raise ModelUnavailableError(
                    "Antalia-2 Mini is not installed. Install it with: "
                    "python -m pip install -e '.[tts]'"
                ) from exc
            # "auto" is left to the package so it can pick CUDA, MPS or CPU; an
            # explicit choice is validated here so an unavailable CUDA request fails
            # with an actionable message.
            device = (
                None
                if self._device_preference == "auto"
                else resolve_device(self._device_preference)
            )
            source: str | Path = (
                self._model_directory if self._model_directory is not None else self.model_name
            )
            if self._model_directory is not None:
                # Loading from the shared downloaded tree (the layout
                # scripts/download_models.py creates: <models>/antalia_mini/release,
                # manifest two levels up). A damaged or partial download surfaces as
                # an actionable checksum error here instead of an opaque package
                # failure. A custom directory without a manifest verifies nothing.
                resolved = self._model_directory.resolve()
                if len(resolved.parents) >= 2:
                    verify_model_cache(resolved.parents[1], "antalia_mini")
            try:
                self._model = Antalia(
                    source,
                    device=device,
                    sample_rate=self.sample_rate,
                    variant=self.variant,
                    revision=None if self._model_directory is not None else self.model_revision,
                    eq=self.eq,
                )
            except Exception as exc:
                raise ModelUnavailableError(
                    f"Could not load Antalia-2 Mini from {source}: {exc}"
                ) from exc
            return self._model

    def synthesize(self, text: str, destination: Path) -> SynthesisResult:
        started = perf_counter()
        model = self._load()
        try:
            speech = model.say(
                text,
                path=str(destination),
                seed=self.seed,
                speed=self.speed,
                steps=self.steps,
                cfg=self.cfg,
                sample_rate=self.sample_rate,
                eq=self.eq,
            )
        except Exception as exc:
            raise SynthesisError(f"Antalia-2 Mini synthesis failed: {exc}") from exc
        if not destination.is_file() or destination.stat().st_size == 0:
            # The package returns empty audio for unpronounceable input instead
            # of raising; surface that as a domain error rather than a blank file.
            raise SynthesisError("Antalia-2 Mini produced no audio for the given text")
        return SynthesisResult(
            text=text,
            normalized_text=model.normalize(text),
            model_name=self.model_name,
            model_revision=self.model_revision,
            variant=self.variant,
            sample_rate=int(getattr(speech, "sample_rate", self.sample_rate)),
            duration_seconds=float(getattr(speech, "duration", 0.0)),
            processing_time_seconds=perf_counter() - started,
            seed=int(getattr(speech, "seed", 0)),
            steps=self.steps,
            cfg=self.cfg,
            speed=self.speed,
        )
