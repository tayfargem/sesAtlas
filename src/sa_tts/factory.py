from sa_core.exceptions import ModelUnavailableError

from .base import TurkishTTSEngine
from .config import TTSConfig
from .engines import AntaliaMiniEngine
from .service import SynthesisService


def create_synthesis_service(config: TTSConfig) -> SynthesisService:
    if not config.enabled:
        raise ModelUnavailableError("Speech synthesis is disabled by configuration")
    engine: TurkishTTSEngine = AntaliaMiniEngine(
        config.model,
        config.model_revision,
        model_directory=config.model_directory,
        variant=config.variant,
        sample_rate=config.sample_rate,
        device_preference=config.device,
        steps=config.steps,
        cfg=config.cfg,
        speed=config.speed,
        seed=config.seed,
        eq=config.eq,
    )
    return SynthesisService(
        engine,
        config.output_directory,
        max_characters=config.max_characters,
        retention_days=config.retention_days,
    )
