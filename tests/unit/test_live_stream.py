from types import SimpleNamespace

import pytest

from speaker_recognition.audio.live_stream import (
    TelephonyLiveStreamHandler,
    parse_stream_command,
)
from speaker_recognition.exceptions import InvalidAudioError


def test_telephony_handler_validates_frames_and_resets_after_processing(demo_config):
    handler = TelephonyLiveStreamHandler(max_duration_seconds=1.0)
    acknowledgement = handler.append(b"\x00\x00\x01\x00" * 800)
    observed = {}

    class Pipeline:
        config = demo_config

        def process(self, path):
            observed["header"] = path.read_bytes()[:4]
            return SimpleNamespace(file=path.name)

    result = handler.process(Pipeline())

    assert acknowledgement["durationSeconds"] == pytest.approx(0.1)
    assert observed["header"] == b"RIFF"
    assert result.file.endswith(".wav")
    assert handler.duration_seconds == 0.0


def test_telephony_handler_rejects_partial_stereo_frame():
    handler = TelephonyLiveStreamHandler(max_duration_seconds=1.0)

    with pytest.raises(InvalidAudioError, match="4-byte alignment"):
        handler.append(b"\x00\x01")


def test_stream_commands_are_explicit_json_messages():
    assert parse_stream_command('{"type":"process"}') == "process"
    with pytest.raises(InvalidAudioError):
        parse_stream_command('{"type":"unknown"}')
