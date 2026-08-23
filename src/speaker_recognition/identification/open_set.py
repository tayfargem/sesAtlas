from speaker_recognition.domain.models import SpeakerCandidate


def decide_identity(
    candidates: list[SpeakerCandidate],
    open_set: bool,
    threshold: float,
    min_margin: float,
) -> tuple[str | None, str, str | None]:
    if not candidates:
        return None, "UNKNOWN", "NO_CANDIDATES"
    top = candidates[0]
    if not open_set:
        return top.speaker_id, "MATCH", None
    if top.score < threshold:
        return None, "UNKNOWN", "BELOW_THRESHOLD"
    if len(candidates) > 1 and top.score - candidates[1].score < min_margin:
        return None, "UNKNOWN", "INSUFFICIENT_MARGIN"
    return top.speaker_id, "MATCH", None
