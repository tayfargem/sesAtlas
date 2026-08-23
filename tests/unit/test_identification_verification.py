import numpy as np

from speaker_recognition.config.models import IdentificationConfig
from speaker_recognition.domain.models import (
    SpeakerCandidate,
    SpeakerProfile,
    SpeechSegment,
)
from speaker_recognition.identification.identifier import SpeakerIdentifier
from speaker_recognition.identification.verifier import SpeakerVerifier


class _Search:
    def __init__(self, candidates):
        self.candidates = candidates
        self.calls = 0

    def search(self, query, top_k, metric=None):
        self.calls += 1
        return self.candidates[:top_k]


def test_disabled_identification_does_not_search():
    search = _Search([SpeakerCandidate("A", 0.99)])
    identifier = SpeakerIdentifier(search, IdentificationConfig(), top_k=5, enabled=False)

    result = identifier.identify(
        np.array([1.0, 0.0], dtype=np.float32),
        "SPEAKER_00",
        [SpeechSegment(0.0, 1.5)],
    )

    assert result.decision == "NOT_RUN"
    assert result.reason == "IDENTIFICATION_DISABLED"
    assert result.speech_duration_seconds == 1.5
    assert search.calls == 0


def test_identification_propagates_candidate_duration_and_reason():
    candidates = [SpeakerCandidate("A", 0.9), SpeakerCandidate("B", 0.5)]
    search = _Search(candidates)
    identifier = SpeakerIdentifier(
        search,
        IdentificationConfig(
            open_set=True,
            similarity_threshold=0.7,
            min_top1_top2_margin=0.1,
        ),
        top_k=2,
    )

    result = identifier.identify(
        np.array([1.0, 0.0], dtype=np.float32),
        "SPEAKER_00",
        [SpeechSegment(0.0, 1.0), SpeechSegment(2.0, 2.5)],
    )

    assert result.identity == "A"
    assert result.decision == "MATCH"
    assert result.reason is None
    assert result.similarity == 0.9
    assert result.speech_duration_seconds == 1.5
    assert result.candidates == candidates


def _profile() -> SpeakerProfile:
    return SpeakerProfile(
        internal_id=1,
        speaker_id="A",
        display_name=None,
        embedding=np.array([1.0, 0.0], dtype=np.float32),
        model_key="unit_test",
        dimension=2,
        reference_count=1,
        normalized=True,
    )


def test_verification_accepts_at_threshold():
    verifier = SpeakerVerifier(threshold=1.0)

    result = verifier.verify("A", np.array([1.0, 0.0], dtype=np.float32), _profile())

    assert result.decision == "ACCEPT"
    assert result.similarity == 1.0


def test_verification_rejects_below_threshold():
    verifier = SpeakerVerifier(threshold=0.5)

    result = verifier.verify("A", np.array([0.0, 1.0], dtype=np.float32), _profile())

    assert result.decision == "REJECT"
    assert result.similarity == 0.0
