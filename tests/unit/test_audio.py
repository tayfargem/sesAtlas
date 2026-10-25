import numpy as np
import pytest

from sa_core.audio import AudioPreprocessor, load_audio, vad_levelled_copy
from sa_core.config.models import (
    AudioConfig,
    VadRobustnessConfig,
)
from sa_core.exceptions import AudioSkippedError, InvalidAudioError
from sa_core.types import (
    AudioData,
    AudioStream,
)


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


def test_stereo_auto_keeps_identical_correlated_channels_separate(tone_factory):
    audio = load_audio(tone_factory("stereo_identical.wav", 440, stereo="identical"))
    streams = AudioPreprocessor(AudioConfig()).streams(audio)
    assert [item.label for item in streams] == ["CHANNEL_0", "CHANNEL_1"]


def test_multichannel_auto_keeps_all_channels_separate():
    samples = np.zeros((3, 16000), dtype=np.float32)
    audio = AudioData(samples, 16000, None)
    streams = AudioPreprocessor(AudioConfig()).streams(audio)
    assert [item.label for item in streams] == ["CHANNEL_0", "CHANNEL_1", "CHANNEL_2"]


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


def test_vad_levelled_copy_never_attenuates_quiet_signal_with_loud_transient():
    samples = np.full(16_000, 0.001, dtype=np.float32)
    samples[8_000] = 1.0  # one loud transient above the -1 dBFS ceiling
    source = AudioStream("transient", samples, 16_000)
    config = VadRobustnessConfig()

    levelled, diagnostics = vad_levelled_copy(source, config)

    assert diagnostics.frame_rms_dbfs < config.target_frame_rms_dbfs
    assert diagnostics.applied_gain_db >= 0.0
    # The quiet body must not shrink: the transient is peak-limited by the
    # clip, not by scaling the whole signal down.
    assert np.allclose(np.delete(levelled.samples, 8_000), 0.001)
    assert (
        float(np.max(np.abs(levelled.samples))) <= 10.0 ** (config.peak_ceiling_dbfs / 20.0) + 1e-6
    )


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


def test_analysis_window_keeps_last_seconds(tone_factory):
    audio = load_audio(tone_factory("tone.wav", 440, duration=0.5))
    processed = AudioPreprocessor(
        AudioConfig(analysis_window_origin="tail", analysis_window_seconds=0.1)
    ).preprocess(audio)
    assert processed.duration_seconds == pytest.approx(0.1)
    assert np.array_equal(processed.samples, audio.samples[:, -1600:])


def test_analysis_window_keeps_first_seconds(tone_factory):
    audio = load_audio(tone_factory("tone.wav", 440, duration=0.5))
    processed = AudioPreprocessor(
        AudioConfig(analysis_window_origin="head", analysis_window_seconds=0.1)
    ).preprocess(audio)
    assert processed.duration_seconds == pytest.approx(0.1)
    assert np.array_equal(processed.samples, audio.samples[:, :1600])


def test_analysis_window_full_and_short_audio_are_noops(tone_factory):
    audio = load_audio(tone_factory("tone.wav", 440, duration=0.5))
    full = AudioPreprocessor(AudioConfig()).preprocess(audio)
    assert full.duration_seconds == pytest.approx(0.5)
    short = AudioPreprocessor(
        AudioConfig(analysis_window_origin="tail", analysis_window_seconds=5.0)
    ).preprocess(audio)
    assert short.duration_seconds == pytest.approx(0.5)


def test_crop_offsets_are_carried_onto_data_and_streams(tone_factory):
    """A tail window crops the head, so timings must know where the stream starts.

    A 0.5 s file cropped to its last 0.1 s begins 0.4 s into the file; head
    windows, full windows and max-duration truncation keep the zero position.
    The offset travels onto the AudioData and every AudioStream built from it,
    so enrolment can record file-relative speech ranges and playback can seek
    the original file to them.
    """
    audio = load_audio(tone_factory("tone.wav", 440, duration=0.5))
    tail = AudioPreprocessor(
        AudioConfig(analysis_window_origin="tail", analysis_window_seconds=0.1)
    ).preprocess(audio)
    assert tail.origin_seconds == pytest.approx(0.4)
    streams = AudioPreprocessor(AudioConfig()).streams(tail)
    assert all(stream.origin_seconds == pytest.approx(0.4) for stream in streams)

    head = AudioPreprocessor(
        AudioConfig(analysis_window_origin="head", analysis_window_seconds=0.1)
    ).preprocess(audio)
    assert head.origin_seconds == 0.0

    truncated = AudioPreprocessor(
        AudioConfig(max_duration_seconds=0.1, over_duration_policy="truncate")
    ).preprocess(audio)
    assert truncated.origin_seconds == 0.0


def test_tail_window_overrides_max_duration_reject(tone_factory):
    audio = load_audio(tone_factory("long.wav", 440, duration=0.5))
    processed = AudioPreprocessor(
        AudioConfig(
            max_duration_seconds=0.1,
            over_duration_policy="reject",
            analysis_window_origin="tail",
            analysis_window_seconds=0.1,
        )
    ).preprocess(audio)
    assert processed.duration_seconds == pytest.approx(0.1)
    assert np.array_equal(processed.samples, audio.samples[:, -1600:])


def test_head_window_overrides_max_duration_truncate(tone_factory):
    audio = load_audio(tone_factory("long.wav", 440, duration=0.5))
    processed = AudioPreprocessor(
        AudioConfig(
            max_duration_seconds=0.2,
            over_duration_policy="truncate",
            analysis_window_origin="head",
            analysis_window_seconds=0.1,
        )
    ).preprocess(audio)
    assert processed.duration_seconds == pytest.approx(0.1)
    assert np.array_equal(processed.samples, audio.samples[:, :1600])


def test_energy_select_merge_picks_louder_channel_per_window():
    sample_rate = 16_000
    window = int(sample_rate * 1.0)
    left = np.zeros((2, window), dtype=np.float32)
    right = np.zeros((2, window), dtype=np.float32)
    left[0] = 0.5  # first window louder on channel 0
    right[1] = 0.9  # second window louder on channel 1
    samples = np.concatenate((left, right), axis=1)
    audio = AudioData(samples, sample_rate, None)

    stream = AudioPreprocessor(
        AudioConfig(channel_mode="mono", mono_merge="energy_select", merge_window_seconds=1.0)
    ).streams(audio)[0]

    expected = np.concatenate((left[0], right[1]))
    assert np.allclose(stream.samples, expected)


def test_energy_select_merge_defers_to_mean_when_mono(tone_factory):
    audio = load_audio(tone_factory("mono.wav", 440))
    stream = AudioPreprocessor(
        AudioConfig(mono_merge="energy_select", merge_window_seconds=1.0)
    ).streams(audio)[0]
    mean = np.mean(audio.samples, axis=0, dtype=np.float32)
    assert np.allclose(stream.samples, np.ascontiguousarray(mean))


def test_skip_policy_skips_too_short_files(tone_factory):
    audio = load_audio(tone_factory("short.wav", 440, duration=0.5))
    with pytest.raises(AudioSkippedError) as excinfo:
        AudioPreprocessor(AudioConfig(min_file_duration_seconds=1.0)).preprocess(audio)
    assert excinfo.value.code == "TOO_SHORT"


def test_skip_policy_error_raises_invalid_audio(tone_factory):
    audio = load_audio(tone_factory("short.wav", 440, duration=0.5))
    with pytest.raises(InvalidAudioError):
        AudioPreprocessor(
            AudioConfig(min_file_duration_seconds=1.0, skip_policy="error")
        ).preprocess(audio)


def test_skip_policy_skips_small_files(tone_factory):
    path = tone_factory("tiny.wav", 440)
    audio = load_audio(path)
    with pytest.raises(AudioSkippedError) as excinfo:
        AudioPreprocessor(AudioConfig(min_file_size_bytes=1_000_000)).preprocess(audio)
    assert excinfo.value.code == "SMALL_FILE"


def test_skip_policy_ignores_missing_size_source():
    audio = AudioData(np.zeros((1, 16_000), dtype=np.float32), 16_000, None)
    processed = AudioPreprocessor(AudioConfig(min_file_size_bytes=1_000_000)).preprocess(audio)
    assert processed.duration_seconds == pytest.approx(1.0)


def test_inference_scope_ignores_skip_rules(tone_factory):
    audio = load_audio(tone_factory("short.wav", 440, duration=0.5))
    processed = AudioPreprocessor(
        AudioConfig(min_file_duration_seconds=1.0, min_file_size_bytes=1_000_000)
    ).preprocess(audio, scope="inference")
    assert processed.duration_seconds == pytest.approx(0.5)


def test_inference_scope_ignores_max_duration_reject(tone_factory):
    audio = load_audio(tone_factory("long.wav", 440, duration=0.5))
    processed = AudioPreprocessor(
        AudioConfig(max_duration_seconds=0.1, over_duration_policy="reject")
    ).preprocess(audio, scope="inference")
    assert processed.duration_seconds == pytest.approx(0.5)


def test_inference_scope_ignores_analysis_window(tone_factory):
    audio = load_audio(tone_factory("tone.wav", 440, duration=0.5))
    processed = AudioPreprocessor(
        AudioConfig(analysis_window_origin="tail", analysis_window_seconds=0.1)
    ).preprocess(audio, scope="inference")
    assert processed.duration_seconds == pytest.approx(0.5)
    np.testing.assert_array_equal(processed.samples, audio.samples)


def test_enrollment_scope_is_the_default_enforcing_limits(tone_factory):
    audio = load_audio(tone_factory("short.wav", 440, duration=0.5))
    with pytest.raises(AudioSkippedError):
        AudioPreprocessor(AudioConfig(min_file_duration_seconds=1.0)).preprocess(audio)
    with pytest.raises(AudioSkippedError):
        AudioPreprocessor(AudioConfig(min_file_duration_seconds=1.0)).preprocess(
            audio, scope="enrollment"
        )


def test_peak_normalization_scales_down_signal_exceeding_unity():
    raw_samples = np.array([[-2.0, -1.0, 0.0, 1.0, 2.0]], dtype=np.float32)
    audio = AudioData(raw_samples, 16000, None)
    config = AudioConfig(normalization="peak")
    processed = AudioPreprocessor(config).preprocess(audio, scope="inference")
    assert float(np.max(np.abs(processed.samples))) == pytest.approx(1.0)
    # Shape is proportionally preserved without clipping distortion
    np.testing.assert_allclose(processed.samples, raw_samples / 2.0)


def test_peak_normalization_leaves_quiet_signal_untouched():
    raw_samples = np.array([[-0.5, 0.0, 0.5]], dtype=np.float32)
    audio = AudioData(raw_samples, 16000, None)
    config = AudioConfig(normalization="peak")
    processed = AudioPreprocessor(config).preprocess(audio, scope="inference")
    np.testing.assert_array_equal(processed.samples, raw_samples)


def test_full_peak_normalization_scales_signal_to_unity():
    raw_samples = np.array([[-0.4, 0.2, 0.5]], dtype=np.float32)
    audio = AudioData(raw_samples, 16000, None)
    config = AudioConfig(normalization="full_peak")
    processed = AudioPreprocessor(config).preprocess(audio, scope="inference")
    assert float(np.max(np.abs(processed.samples))) == pytest.approx(1.0)
    np.testing.assert_allclose(processed.samples, raw_samples / 0.5)


def test_soft_clipping_saturates_without_hard_clip():
    raw_samples = np.array([[-5.0, -1.0, 0.0, 1.0, 5.0]], dtype=np.float32)
    audio = AudioData(raw_samples, 16000, None)
    config = AudioConfig(normalization="soft_clip")
    processed = AudioPreprocessor(config).preprocess(audio, scope="inference")
    assert float(np.max(np.abs(processed.samples))) <= 1.0
    np.testing.assert_allclose(processed.samples, np.tanh(raw_samples))


def test_none_normalization_allows_unconstrained_amplitudes():
    raw_samples = np.array([[-2.5, 0.0, 2.5]], dtype=np.float32)
    audio = AudioData(raw_samples, 16000, None)
    config = AudioConfig(normalization="none")
    processed = AudioPreprocessor(config).preprocess(audio, scope="inference")
    np.testing.assert_array_equal(processed.samples, raw_samples)


def test_loader_does_not_clip_raw_audio(tmp_path):
    import soundfile as sf

    test_wav = tmp_path / "overshot.wav"
    raw = np.array([[-1.8, 0.0, 1.8]], dtype=np.float32).T
    sf.write(test_wav, raw, 16000, subtype="FLOAT")
    loaded = load_audio(test_wav)
    assert float(np.max(np.abs(loaded.samples))) > 1.5
