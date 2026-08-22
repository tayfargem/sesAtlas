import numpy as np
import pytest

from speaker_recognition.audio import AudioPreprocessor, load_audio
from speaker_recognition.config.models import AudioConfig
from speaker_recognition.exceptions import InvalidAudioError


def test_resampling_and_canonical_shape(tone_factory):
    path = tone_factory("tone.wav", 440)
    audio = load_audio(path)
    processed = AudioPreprocessor(AudioConfig(target_sample_rate=8000)).preprocess(audio)
    assert processed.sample_rate == 8000
    assert processed.samples.dtype == np.float32
    assert processed.samples.ndim == 2


def test_stereo_auto_downmixes_strongly_correlated_channels(tone_factory):
    audio = load_audio(tone_factory("stereo.wav", 440, stereo=True))
    streams = AudioPreprocessor(AudioConfig()).streams(audio)
    assert [item.label for item in streams] == ["SPEAKER_00"]


def test_duration_reject(tone_factory):
    audio = load_audio(tone_factory("long.wav", 440, duration=0.5))
    with pytest.raises(InvalidAudioError):
        AudioPreprocessor(AudioConfig(max_duration_seconds=0.1)).preprocess(audio)


def test_duration_truncate(tone_factory):
    audio = load_audio(tone_factory("long.wav", 440, duration=0.5))
    result = AudioPreprocessor(
        AudioConfig(max_duration_seconds=0.1, over_duration_policy="truncate")
    ).preprocess(audio)
    assert result.duration_seconds == pytest.approx(0.1)
