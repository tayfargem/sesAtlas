import json
import shutil
import threading
from dataclasses import asdict
from datetime import UTC, date, datetime
from pathlib import Path
from uuid import uuid4

from sa_core.exceptions import SynthesisBusyError, SynthesisError

from .base import SynthesisResult, TurkishTTSEngine

#: C0 controls that are never legitimate in speech text; ordinary whitespace
#: (tab, newline, carriage return) is allowed.
_CONTROL_CHARACTERS = frozenset(chr(code) for code in range(0x20)) - {"\t", "\n", "\r"}

#: Fixed attribution every synthesis result carries so an artifact can never be
#: mistaken for a human recording once it leaves the server.
ATTRIBUTION: dict[str, str] = {
    "name": "Antalia-2 Mini",
    "author": "PatientDesk AI",
    "source": "https://huggingface.co/cloud0day3/antalia-mini",
    "license": "Apache-2.0",
    "notice": (
        "Synthetic speech. Antalia-2 Mini is one non-human voice; it does not "
        "clone or impersonate a real person. Disclose synthetic audio to listeners."
    ),
}


class SynthesisService:
    """Turns validated text into a persistent WAV + JSON artifact pair."""

    def __init__(
        self,
        engine: TurkishTTSEngine,
        output_directory: Path,
        *,
        max_characters: int = 2000,
        retention_days: int = 30,
    ):
        self.engine = engine
        self.output_directory = output_directory
        self.max_characters = max_characters
        self.retention_days = retention_days
        self._lock = threading.Lock()

    def _validate(self, text: str) -> str:
        stripped = text.strip()
        if not stripped:
            raise SynthesisError("Text is required for speech synthesis")
        if len(stripped) > self.max_characters:
            raise SynthesisError(
                f"Text exceeds the {self.max_characters}-character synthesis limit"
            )
        if any(character in _CONTROL_CHARACTERS for character in stripped):
            raise SynthesisError("Text contains unsupported control characters")
        return stripped

    def _sweep_expired(self) -> None:
        """Remove date folders older than ``retention_days`` before a new run.

        Synthesized speech can quote call content, so retention stays bounded:
        each run lazily sweeps the date-named folders it shares the store with.
        Foreign entries are left untouched and a failed removal never fails the
        synthesis that triggered it.
        """
        today = datetime.now(UTC).date()
        if not self.output_directory.exists():
            return
        for entry in self.output_directory.iterdir():
            if not entry.is_dir():
                continue
            try:
                folder_date = date.fromisoformat(entry.name)
            except ValueError:
                continue
            if (today - folder_date).days > self.retention_days:
                shutil.rmtree(entry, ignore_errors=True)

    def synthesize(self, text: str) -> tuple[SynthesisResult, dict[str, str]]:
        payload_text = self._validate(text)
        if not self._lock.acquire(blocking=False):
            raise SynthesisBusyError("Another synthesis is already running")
        try:
            self._sweep_expired()
            now = datetime.now(UTC)
            run_id = f"{now.strftime('%H%M%S')}-{uuid4().hex[:8]}"
            run_directory = self.output_directory / now.date().isoformat() / run_id
            run_directory.mkdir(parents=True, exist_ok=False)
            try:
                result = self.engine.synthesize(payload_text, run_directory / "speech.wav")
            except Exception:
                shutil.rmtree(run_directory, ignore_errors=True)
                raise
            metadata = {
                "runId": run_id,
                "createdAt": now.isoformat(),
                "synthetic": True,
                "audioKind": "synthetic_speech",
                "attribution": dict(ATTRIBUTION),
                "result": asdict(result),
            }
            (run_directory / "result.json").write_text(
                json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
            )
            # Artifact paths are relative to tts.output_directory: the client
            # learns where the run sits without the response disclosing the
            # server's absolute layout.
            relative_run = f"{now.date().isoformat()}/{run_id}"
            return result, {
                "runId": run_id,
                "audioPath": f"{relative_run}/speech.wav",
                "metadataPath": f"{relative_run}/result.json",
            }
        finally:
            self._lock.release()
