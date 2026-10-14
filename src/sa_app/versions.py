from typing import Final

from sa_speaker.calibration import SCORING_VERSION


def module_version(minor: int, patch: int = 0) -> str:
    """Render a module contract version whose major is always 0 (pre-1.0 development).

    SesAtlas has no release yet, so module contract versions keep MAJOR at 0: a
    module bumps its MINOR on a breaking contract change and PATCH on compatible
    fixes. Only an explicitly owner-approved product release (see
    ``scripts/bump_version.py``) may move major versions.
    """
    return f"0.{minor}.{patch}"


ALGORITHM_VERSIONS: Final[dict[str, str]] = {
    "audio": module_version(1),
    "embedding": module_version(1),
    "matching": module_version(SCORING_VERSION),
    "identification": module_version(1),
    "enrollment": module_version(2),
    "emotion": module_version(1),
    "transcription": module_version(1),
    "synthesis": module_version(1),
}
