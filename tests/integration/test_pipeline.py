import pytest

from speaker_recognition.exceptions import EnrollmentValidationError
from speaker_recognition.pipeline import create_services


def test_enrollment_identification_verification_and_process(demo_config, tone_factory):
    runtime = create_services(demo_config)
    try:
        a1 = tone_factory("a1.wav", 300)
        a2 = tone_factory("a2.wav", 300)
        b1 = tone_factory("b1.wav", 900)
        b2 = tone_factory("b2.wav", 900)
        runtime.enrollment.enroll("A", [a1, a2])
        runtime.enrollment.enroll("B", [b1, b2])
        result = runtime.pipeline.process(a1)
        assert result.speakers[0].identity == "A"
        assert runtime.pipeline.verify(a1, "A").decision == "ACCEPT"
        assert runtime.pipeline.diarize(a1)[0].speaker_label == "SPEAKER_00"
    finally:
        runtime.close()


def test_stereo_pipeline_bypasses_diarization(demo_config, tone_factory):
    demo_config.audio.channel_mode = "auto"
    demo_config.audio.prefer_channel_separation = True
    demo_config.diarization.enabled = True
    demo_config.diarization.provider = "fake"
    runtime = create_services(demo_config)
    try:
        path = tone_factory("stereo.wav", 300, stereo=True)
        result = runtime.pipeline.process(path)
        assert result.diarization_enabled is True
        assert all(not item.speaker_label.startswith("CHANNEL_") for item in result.speakers)
    finally:
        runtime.close()


def test_explicit_stereo_split_overrides_correlation_guard(demo_config, tone_factory):
    demo_config.audio.channel_mode = "split_channels"
    runtime = create_services(demo_config)
    try:
        result = runtime.pipeline.process(tone_factory("explicit-stereo.wav", 300, stereo=True))
        assert [item.speaker_label for item in result.speakers] == ["CHANNEL_0", "CHANNEL_1"]
    finally:
        runtime.close()


def test_fake_diarization_path(demo_config, tone_factory):
    demo_config.diarization.enabled = True
    demo_config.diarization.provider = "fake"
    demo_config.embedding.min_segment_seconds = 0.1
    runtime = create_services(demo_config)
    try:
        result = runtime.pipeline.process(tone_factory("mono.wav", 300, duration=0.5))
        assert [item.speaker_label for item in result.speakers] == ["SPEAKER_00", "SPEAKER_01"]
    finally:
        runtime.close()


def test_identification_feature_flag(demo_config, tone_factory):
    demo_config.identification.enabled = False
    runtime = create_services(demo_config)
    try:
        result = runtime.pipeline.process(tone_factory("mono.wav", 300))
        assert result.speakers[0].decision == "NOT_RUN"
    finally:
        runtime.close()


def test_reference_audio_storage_is_opt_in(demo_config, tone_factory):
    demo_config.enrollment.store_reference_audio = True
    runtime = create_services(demo_config)
    try:
        files = [tone_factory("a1.wav", 300), tone_factory("a2.wav", 300)]
        runtime.enrollment.enroll("A", files)
        assert len(list(demo_config.paths.enrollment.rglob("*.wav"))) == 2
    finally:
        runtime.close()


def test_enrollment_uses_total_speech_duration_instead_of_file_count(demo_config, tone_factory):
    demo_config.enrollment.min_total_speech_seconds = 0.4
    demo_config.enrollment.max_total_speech_seconds = 2.0
    runtime = create_services(demo_config)
    try:
        single = runtime.enrollment.enroll(
            "single",
            [tone_factory("single.wav", 300, duration=0.5)],
        )
        assert single.reference_count == 1
        assert single.speech_duration_seconds == pytest.approx(0.5)

        many = runtime.enrollment.enroll(
            "many",
            [tone_factory(f"many-{index}.wav", 400 + index, duration=0.2) for index in range(6)],
        )
        assert many.reference_count == 6
        assert many.speech_duration_seconds == pytest.approx(1.2)
    finally:
        runtime.close()


@pytest.mark.parametrize(
    ("minimum", "maximum"),
    [(0.6, 1.0), (0.1, 0.4)],
)
def test_enrollment_rejects_total_speech_outside_range(demo_config, tone_factory, minimum, maximum):
    demo_config.enrollment.min_total_speech_seconds = minimum
    demo_config.enrollment.max_total_speech_seconds = maximum
    runtime = create_services(demo_config)
    try:
        with pytest.raises(EnrollmentValidationError, match="total speech"):
            runtime.enrollment.enroll(
                "A",
                [tone_factory("outside-range.wav", 300, duration=0.5)],
            )
    finally:
        runtime.close()
