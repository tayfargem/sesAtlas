import json
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from sa_core.utils import sweep_expired_date_folders

from .base import STTResult, TurkishSTTEngine


class TranscriptionService:
    def __init__(
        self,
        engine: TurkishSTTEngine,
        output_directory: Path,
        *,
        retention_days: int = 30,
    ):
        self.engine = engine
        self.output_directory = output_directory
        self.retention_days = retention_days

    def _sweep_expired(self) -> None:
        """Remove date folders older than ``retention_days`` before writing a new run.

        Transcript artifacts carry call content, so retention stays bounded: each run
        lazily sweeps the date-named folders it shares the store with. This used to be
        a verbatim copy of the same method in the TTS store; the shared sweep now
        defines the policy once.
        """
        sweep_expired_date_folders(self.output_directory, self.retention_days)

    def transcribe(self, audio: str | Path, source_name: str) -> tuple[STTResult, dict[str, str]]:
        self._sweep_expired()
        result = self.engine.transcribe(audio)
        now = datetime.now(UTC)
        run_id = f"{now.strftime('%H%M%S')}-{uuid4().hex[:8]}"
        run_directory = self.output_directory / now.date().isoformat() / run_id
        run_directory.mkdir(parents=True, exist_ok=False)
        text_path = run_directory / "transcript.txt"
        json_path = run_directory / "result.json"
        text_path.write_text(result.text + "\n", encoding="utf-8")
        payload = {
            "runId": run_id,
            "createdAt": now.isoformat(),
            "sourceName": Path(source_name).name,
            "result": asdict(result),
        }
        json_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        # Artifact paths are relative to stt.output_directory: the client
        # learns where the run sits inside the transcript store without the
        # response disclosing the server's absolute layout.
        relative_run = f"{now.date().isoformat()}/{run_id}"
        return result, {
            "runId": run_id,
            "textPath": f"{relative_run}/transcript.txt",
            "metadataPath": f"{relative_run}/result.json",
        }
