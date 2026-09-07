import numpy as np
import pytest

from speaker_recognition.audio import AudioPreprocessor, load_audio, vad_levelled_copy
from speaker_recognition.config.models import AudioConfig, VadRobustnessConfig
from speaker_recognition.domain.models import AudioStream
from speaker_recognition.exceptions import InvalidAudioError


def test_resampling_and_canonical_shape(tone_factory):
    path = tone_factory("tone.wav", 440)
    audio = load_audio(path)
    processed = AudioPreprocessor(AudioConfig(target_sample_rate=8000)).preprocess(audio)
    assert processed.sample_rate == 8000
    assert processed.samples.dtype == np.float32
    assert processed.samples.ndim == 2


def test_stereo_auto_keeps_antiphase_channels_separate(tone_factory):
    audio = load_audio(tone_factory("stereo.wav", 440, stereo=True))
    streams = AudioPreprocessor(AudioConfig()).streams(audio)
    assert [item.label for item in streams] == ["CHANNEL_0", "CHANNEL_1"]


def test_vad_levelled_copy_raises_quiet_signal_without_changing_source():
    source = AudioStream("mono", np.full(16_000, 0.001, dtype=np.float32), 16_000)

    levelled, diagnostics = vad_levelled_copy(source, VadRobustnessConfig())

    assert diagnostics.applied_gain_db == pytest.approx(20.0)
    assert np.max(np.abs(levelled.samples)) == pytest.approx(0.01)
    assert np.max(np.abs(source.samples)) == pytest.approx(0.001)


def test_vad_levelled_copy_does_not_amplify_silence_or_loud_signal():
    config = VadRobustnessConfig()
    silence, silent_diagnostics = vad_levelled_copy(
        AudioStream("silence", np.zeros(16_000, dtype=np.float32), 16_000), config
    )
    loud, loud_diagnostics = vad_levelled_copy(
        AudioStream("loud", np.full(16_000, 0.2, dtype=np.float32), 16_000), config
    )

    assert silent_diagnostics.is_silent is True
    assert silent_diagnostics.applied_gain_db == 0.0
    assert np.array_equal(silence.samples, np.zeros(16_000, dtype=np.float32))
    assert loud_diagnostics.applied_gain_db == 0.0
    assert np.array_equal(loud.samples, np.full(16_000, 0.2, dtype=np.float32))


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
