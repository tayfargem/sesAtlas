from types import SimpleNamespace

import pytest

from sa_app.streaming.live_stream import (
    TelephonyLiveStreamHandler,
    parse_stream_command,
)
from sa_core.exceptions import InvalidAudioError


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


def test_telephony_handler_emits_ten_second_windows_every_five_seconds():
    handler = TelephonyLiveStreamHandler(max_duration_seconds=30)
    handler.append(b"\x00\x00\x00\x00" * (8_000 * 20))

    windows = handler.emotion_windows(10, 5)

    assert [(sequence, start, end) for sequence, start, end, _ in windows] == [
        (1, 0, 10),
        (2, 5, 15),
        (3, 10, 20),
    ]
    assert all(len(pcm) == 10 * 8_000 * 4 for *_, pcm in windows)
    generation = handler.generation
    handler.reset()
    assert handler.generation == generation + 1
    assert handler.emotion_windows(10, 5) == []


def test_telephony_handler_window_audio_produces_audio_data():
    handler = TelephonyLiveStreamHandler(max_duration_seconds=30)
    pcm = b"\x00\x00\x00\x00" * 8_000
    audio = handler.window_audio(pcm)

    assert audio.channels == 2
    assert audio.sample_rate == 8_000
    assert audio.samples.shape == (2, 8_000)
    assert audio.duration_seconds == pytest.approx(1.0)
    with pytest.raises(InvalidAudioError, match="empty"):
        handler.window_audio(b"")
