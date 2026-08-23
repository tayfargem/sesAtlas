import json
from pathlib import Path

import pytest

from speaker_recognition.config.models import STTConfig
from speaker_recognition.exceptions import ModelUnavailableError
from speaker_recognition.stt import (
    STTResult,
    TranscriptionService,
    TranscriptSegment,
    TurkishSTTEngine,
    create_transcription_service,
)


class RecordingEngine(TurkishSTTEngine):
    def __init__(self):
        self.audio: Path | None = None

    def transcribe(self, audio: str | Path, *, return_timestamps: bool = True) -> STTResult:
        assert return_timestamps is True
        self.audio = Path(audio)
        return STTResult(
            text="Merhaba dünya.",
            segments=[TranscriptSegment(0.0, 1.25, "Merhaba dünya.", -0.2)],
            processing_time_seconds=0.125,
            model_name="test-model",
        )


def test_disabled_stt_factory_fails_without_importing_optional_runtimes():
    with pytest.raises(ModelUnavailableError, match="disabled"):
        create_transcription_service(STTConfig())


def test_transcription_service_persists_text_and_metadata_by_run(tmp_path):
    audio = tmp_path / "sample.wav"
    audio.write_bytes(b"audio")
    engine = RecordingEngine()
    service = TranscriptionService(engine, tmp_path / "transcripts")

    result, artifacts = service.transcribe(audio, "../müşteri.wav")

    assert result.text == "Merhaba dünya."
    assert engine.audio == audio
    text_path = Path(artifacts["textPath"])
    metadata_path = Path(artifacts["metadataPath"])
    assert text_path.read_text(encoding="utf-8") == "Merhaba dünya.\n"
    payload = json.loads(metadata_path.read_text(encoding="utf-8"))
    assert payload["sourceName"] == "müşteri.wav"
    assert payload["result"]["segments"][0]["end_seconds"] == 1.25
    assert text_path.parent == metadata_path.parent
    assert text_path.parent.parent.parent == tmp_path / "transcripts"


@pytest.mark.parametrize("provider", ["faster_whisper", "wav2vec2", "noisy_whisper"])
def test_stt_provider_options_validate(provider):
    assert STTConfig(provider=provider).provider == provider
