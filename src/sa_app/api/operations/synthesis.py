"""Synthesis operation for the inference executor."""

from __future__ import annotations

from typing import Any

from sa_app.api.serializers import serialize, synthesis_payload



def op_synthesize(runtime: Any, *, text: str | None = None, **kwargs: Any) -> dict[str, Any]:
    if runtime.synthesis is None:
        from sa_core.exceptions import ModelUnavailableError

        raise ModelUnavailableError("Speech synthesis is disabled")
    speech_result, speech_artifacts = runtime.synthesis.synthesize(text or "")
    return synthesis_payload(speech_result, speech_artifacts)


OPERATIONS = {"synthesize": op_synthesize}