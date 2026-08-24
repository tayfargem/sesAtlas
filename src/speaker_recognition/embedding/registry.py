"""Static provenance metadata describing how speaker signatures were extracted.

The registry intentionally contains plain data only so it can be imported
without loading any optional heavyweight dependency.
"""

from typing import Any, Final

_EMBEDDING_MODEL_INFO: Final[dict[str, dict[str, str]]] = {
    "fake_deterministic": {
        "label": "Deterministik sahte model",
        "approach": "Test ve doğrulama için sabit vektör üreten sahte embedding sağlayıcısı",
        "provider": "fake",
    },
    "campplus_3dspeaker_16k": {
        "label": "CAM++ (3D-Speaker)",
        "approach": "CAM++ derin konuşmacı embedding ağı, 16 kHz 3D-Speaker eğitimi",
        "provider": "campplus",
    },
    "ecapa_speechbrain_voxceleb": {
        "label": "ECAPA-TDNN (SpeechBrain)",
        "approach": "SpeechBrain ECAPA-TDNN mimarisi, VoxCeleb ile eğitilmiş konuşmacı embedding'i",
        "provider": "ecapa",
    },
}

_REDIMNET_PREFIX = "redimnet2_"


def describe_embedding_model(model_key: str) -> dict[str, Any]:
    """Return human-readable provenance metadata for one embedding model key."""
    info = _EMBEDDING_MODEL_INFO.get(model_key)
    if info is not None:
        return {"key": model_key, **info}
    if model_key.startswith(_REDIMNET_PREFIX):
        variant = model_key[len(_REDIMNET_PREFIX) :]
        return {
            "key": model_key,
            "label": f"RedimNet v2 ({variant})",
            "approach": "RedimNet v2 derin sinir ağı konuşmacı embedding'i",
            "provider": "redimnet2",
        }
    return {
        "key": model_key,
        "label": model_key,
        "approach": "Bu anahtar için kayıtlı açıklama yok",
        "provider": "bilinmiyor",
    }


def known_embedding_models() -> list[dict[str, Any]]:
    """Return provenance metadata for every known embedding model key."""
    return [describe_embedding_model(key) for key in sorted(_EMBEDDING_MODEL_INFO)]
