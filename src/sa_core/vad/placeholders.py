"""Selectable-but-unwired VAD backends.

``vad.provider`` lists ``pyannote`` and ``webrtc`` so an operator can see the full
option set the comparison document describes, and a saved configuration that names one
of them still loads. Neither runtime is wired up yet: choosing one raises an actionable
:class:`~sa_core.exceptions.ModelUnavailableError` at warm-up (so ``/ready`` reports it)
rather than importing a heavyweight dependency or silently falling back to another
backend and producing results the operator did not ask for.

See ``docs/engines/vad-providers.md`` for what each backend would bring and why it is
still a placeholder.
"""

from typing import NoReturn

from sa_core.exceptions import ModelUnavailableError
from sa_core.types import AudioStream, SpeechSegment

from .base import VoiceActivityDetector

_INSTALL_HINTS = {
    "pyannote": (
        "pyannote.audio segmentation needs the 'pyannote' runtime and a gated model "
        "acceptance; it is not implemented yet."
    ),
    "webrtc": ("WebRTC VAD needs the 'webrtc' runtime (libfvad); it is not implemented yet."),
}


class PlaceholderVoiceActivityDetector(VoiceActivityDetector):
    """A named backend the factory can hand out but that refuses to run."""

    def __init__(self, provider: str) -> None:
        self.provider = provider

    def _refuse(self) -> NoReturn:
        hint = _INSTALL_HINTS.get(
            self.provider, f"The {self.provider} VAD backend is not implemented yet."
        )
        raise ModelUnavailableError(
            f"vad.provider={self.provider!r} is a placeholder. {hint} "
            "Select 'firered' or 'silero' for a working backend."
        )

    def warm_up(self) -> None:
        self._refuse()

    def detect(self, audio: AudioStream) -> list[SpeechSegment]:
        self._refuse()
