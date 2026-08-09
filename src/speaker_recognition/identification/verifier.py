import numpy as np

from speaker_recognition.domain.models import SpeakerProfile, VerificationResult
from speaker_recognition.utils.normalization import normalize_l2


class SpeakerVerifier:
    def __init__(self, threshold: float):
        self.threshold = threshold

    def verify(
        self, speaker_id: str, query: np.ndarray, profile: SpeakerProfile
    ) -> VerificationResult:
        similarity = float(normalize_l2(query) @ normalize_l2(profile.embedding))
        return VerificationResult(
            speaker_id=speaker_id,
            decision="ACCEPT" if similarity >= self.threshold else "REJECT",
            similarity=similarity,
            threshold=self.threshold,
        )
