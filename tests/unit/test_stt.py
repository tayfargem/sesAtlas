import json
from pathlib import Path

import pytest

from sa_core.exceptions import ModelUnavailableError
from sa_stt import (
    STTConfig,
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
        create_transcription_service(STTConfig(enabled=False))


def test_transcription_service_persists_text_and_metadata_by_run(tmp_path):
    audio = tmp_path / "sample.wav"
    audio.write_bytes(b"audio")
    engine = RecordingEngine()
    service = TranscriptionService(engine, tmp_path / "transcripts")

    result, artifacts = service.transcribe(audio, "../müşteri.wav")

    assert result.text == "Merhaba dünya."
    assert engine.audio == audio
    # Artifact paths are relative to the transcript store: the response must
    # not disclose the server's absolute layout.
    assert not Path(artifacts["textPath"]).is_absolute()
    text_path = tmp_path / "transcripts" / artifacts["textPath"]
    metadata_path = tmp_path / "transcripts" / artifacts["metadataPath"]
    assert text_path.read_text(encoding="utf-8") == "Merhaba dünya.\n"
    payload = json.loads(metadata_path.read_text(encoding="utf-8"))
    assert payload["sourceName"] == "müşteri.wav"
    assert payload["result"]["segments"][0]["end_seconds"] == 1.25
    assert text_path.parent == metadata_path.parent
    assert text_path.parent.parent.parent == tmp_path / "transcripts"


def test_transcription_service_sweeps_expired_date_folders(tmp_path):
    """Retention regression guard: date folders older than retention_days are
    removed before a new run; fresh ones and foreign entries stay."""
    store = tmp_path / "transcripts"
    expired = store / "2020-01-01" / "old-run"
    fresh = store / "2999-01-01" / "new-run"
    foreign = store / "not-a-date.txt"
    for folder in (expired, fresh):
        folder.mkdir(parents=True)
        (folder / "transcript.txt").write_text("eski\n", encoding="utf-8")
    foreign.write_text("keep me", encoding="utf-8")
    service = TranscriptionService(RecordingEngine(), store, retention_days=30)

    result, artifacts = service.transcribe(tmp_path / "sample.wav", "a.wav")

    assert result.text == "Merhaba dünya."
    assert not expired.exists()
    assert fresh.exists()
    assert foreign.exists()
    assert (store / Path(artifacts["textPath"]).parts[0]).exists()


@pytest.mark.parametrize("provider", ["faster_whisper", "wav2vec2", "noisy_whisper"])
def test_stt_provider_options_validate(provider):
    assert STTConfig(provider=provider).provider == provider
