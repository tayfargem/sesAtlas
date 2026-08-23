from pathlib import Path

from speaker_recognition.exceptions import ModelUnavailableError


def _load_rttm(path: Path):
    try:
        from pyannote.core import Annotation, Segment
    except ImportError as exc:
        raise ModelUnavailableError(
            "DER evaluation requires the 'benchmark' optional dependencies"
        ) from exc
    annotations: dict[str, Annotation] = {}
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if not line.strip() or line.startswith("#"):
                continue
            fields = line.split()
            if len(fields) < 8 or fields[0] != "SPEAKER":
                raise ValueError(f"Invalid RTTM line in {path}: {line.rstrip()}")
            file_id = fields[1]
            start = float(fields[3])
            duration = float(fields[4])
            speaker = fields[7]
            annotation = annotations.setdefault(file_id, Annotation(uri=file_id))
            annotation[Segment(start, start + duration)] = speaker
    return annotations


def diarization_error_rate(reference: Path, hypothesis: Path) -> dict[str, float | int]:
    try:
        from pyannote.metrics.diarization import DiarizationErrorRate
    except ImportError as exc:
        raise ModelUnavailableError(
            "DER evaluation requires the 'benchmark' optional dependencies"
        ) from exc
    references = _load_rttm(reference)
    hypotheses = _load_rttm(hypothesis)
    metric = DiarizationErrorRate()
    missing = sorted(set(references) - set(hypotheses))
    if missing:
        raise ValueError(f"Hypothesis RTTM is missing files: {', '.join(missing)}")
    for file_id, annotation in references.items():
        metric(annotation, hypotheses[file_id])
    return {"der": float(abs(metric)), "files": len(references)}
