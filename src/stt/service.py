import json
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from .base import STTResult, TurkishSTTEngine


class TranscriptionService:
    def __init__(self, engine: TurkishSTTEngine, output_directory: Path):
        self.engine = engine
        self.output_directory = output_directory

    def transcribe(self, audio: str | Path, source_name: str) -> tuple[STTResult, dict[str, str]]:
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
        return result, {
            "runId": run_id,
            "textPath": str(text_path),
            "metadataPath": str(json_path),
        }
