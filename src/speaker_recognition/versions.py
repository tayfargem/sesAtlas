from typing import Final

from speaker_recognition.calibration import SCORING_VERSION

ALGORITHM_VERSIONS: Final[dict[str, str]] = {
    "audio": "1.0.0",
    "embedding": "1.0.0",
    "matching": f"{SCORING_VERSION}.0.0",
    "identification": "1.0.0",
    "enrollment": "2.0.0",
    "emotion": "1.0.0",
    "transcription": "1.0.0",
}
