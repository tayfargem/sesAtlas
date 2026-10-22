from sa_speaker.identification import decide_identity
from sa_speaker.types import SpeakerCandidate


def candidates(first=0.8, second=0.6):
    return [SpeakerCandidate("A", first), SpeakerCandidate("B", second)]


def test_match_requires_threshold_and_margin():
    assert decide_identity(candidates(), True, 0.7, 0.05)[:2] == ("A", "MATCH")


def test_unknown_below_threshold():
    assert decide_identity(candidates(0.69, 0.2), True, 0.7, 0.05)[1:] == (
        "UNKNOWN",
        "BELOW_THRESHOLD",
    )


def test_unknown_on_small_margin():
    assert decide_identity(candidates(0.8, 0.78), True, 0.7, 0.05)[2] == "INSUFFICIENT_MARGIN"


def test_single_candidate_does_not_require_margin():
    assert decide_identity([SpeakerCandidate("A", 0.8)], True, 0.7, 0.5)[0] == "A"


def test_closed_set_returns_top_one():
    assert decide_identity(candidates(0.1, 0.0), False, 0.7, 0.5)[0] == "A"


def test_no_candidates_is_unknown():
    assert decide_identity([], True, 0.7, 0.05) == (None, "UNKNOWN", "NO_CANDIDATES")


def test_nan_candidate_score_is_unknown():
    assert decide_identity([SpeakerCandidate("A", float("nan"))], True, 0.7, 0.05) == (
        None,
        "UNKNOWN",
        "BELOW_THRESHOLD",
    )


def test_inf_candidate_score_is_unknown():
    assert decide_identity([SpeakerCandidate("A", float("inf"))], True, 0.7, 0.05) == (
        None,
        "UNKNOWN",
        "BELOW_THRESHOLD",
    )


def test_second_candidate_nan_score_is_insufficient_margin():
    assert decide_identity(
        [SpeakerCandidate("A", 0.9), SpeakerCandidate("B", float("nan"))], True, 0.7, 0.05
    ) == (None, "UNKNOWN", "INSUFFICIENT_MARGIN")
