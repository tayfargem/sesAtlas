import pytest

from sa_app.config.assembly import overlay_config
from sa_app.orchestration.services import create_services
from sa_core.exceptions import EnrollmentValidationError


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
    demo_config = overlay_config(
        demo_config,
        audio={"channel_mode": "auto", "prefer_channel_separation": True},
        diarization={"enabled": True, "provider": "fake"},
    )
    runtime = create_services(demo_config)
    try:
        path = tone_factory("stereo.wav", 300, stereo="identical")
        result = runtime.pipeline.process(path)
        assert result.diarization_enabled is True
        assert all(not item.speaker_label.startswith("CHANNEL_") for item in result.speakers)
    finally:
        runtime.close()


def test_explicit_stereo_split_overrides_correlation_guard(demo_config, tone_factory):
    demo_config = overlay_config(demo_config, audio={"channel_mode": "split_channels"})
    runtime = create_services(demo_config)
    try:
        result = runtime.pipeline.process(tone_factory("explicit-stereo.wav", 300, stereo=True))
        assert [item.speaker_label for item in result.speakers] == ["CHANNEL_0", "CHANNEL_1"]
    finally:
        runtime.close()


def test_fake_diarization_path(demo_config, tone_factory):
    demo_config = overlay_config(
        demo_config,
        diarization={"enabled": True, "provider": "fake"},
        embedding={"min_segment_seconds": 0.1},
    )
    runtime = create_services(demo_config)
    try:
        result = runtime.pipeline.process(tone_factory("mono.wav", 300, duration=0.5))
        assert [item.speaker_label for item in result.speakers] == ["SPEAKER_00", "SPEAKER_01"]
    finally:
        runtime.close()


def test_detected_speaker_clips_reproduce_analysis_segments(demo_config, tone_factory):
    demo_config = overlay_config(
        demo_config,
        diarization={"enabled": True, "provider": "fake"},
        embedding={"min_segment_seconds": 0.1},
    )
    runtime = create_services(demo_config)
    try:
        path = tone_factory("two-speakers.wav", 300, duration=1.0)
        labels = [item.speaker_label for item in runtime.pipeline.process(path).speakers]
        assert len(labels) == 2
        for label in labels:
            extracted = runtime.pipeline.detected_speaker_clips(path, label)
            assert extracted["sample_rate"] > 0
            assert extracted["speech_seconds"] > 0
            assert extracted["clips"]
            for clip in extracted["clips"]:
                assert clip.ndim == 1
                assert clip.size > 0
        with pytest.raises(KeyError):
            runtime.pipeline.detected_speaker_clips(path, "SPEAKER_99")
    finally:
        runtime.close()


def test_detected_speaker_clips_keep_stereo_channel_separation(demo_config, tone_factory):
    demo_config = overlay_config(demo_config, audio={"channel_mode": "split_channels"})
    runtime = create_services(demo_config)
    try:
        path = tone_factory("channels.wav", 300, duration=1.0, stereo=True)
        labels = [item.speaker_label for item in runtime.pipeline.process(path).speakers]
        assert labels == ["CHANNEL_0", "CHANNEL_1"]
        for label in labels:
            extracted = runtime.pipeline.detected_speaker_clips(path, label)
            assert extracted["stream_label"] == label
            assert all(clip.ndim == 1 for clip in extracted["clips"])
    finally:
        runtime.close()


def test_identification_feature_flag(demo_config, tone_factory):
    demo_config = overlay_config(demo_config, identification={"enabled": False})
    runtime = create_services(demo_config)
    try:
        result = runtime.pipeline.process(tone_factory("mono.wav", 300))
        assert result.speakers[0].decision == "NOT_RUN"
    finally:
        runtime.close()


def test_enrollment_records_speech_segments_instead_of_copies(demo_config, tone_factory):
    """Enrolment keeps each reference's speech range, not a copy of its audio.

    The range is what playback seeks to in the original file, so the store the
    copy mechanism used stays empty even with the (deprecated) switch on.
    """
    demo_config = overlay_config(
        demo_config, enrollment={"store_reference_audio": True, "aggregation": "multi_reference"}
    )
    runtime = create_services(demo_config)
    try:
        files = [tone_factory("a1.wav", 300), tone_factory("a2.wav", 320)]
        runtime.enrollment.enroll("A", files)
        assert not list(demo_config.paths.enrollment.rglob("*.wav"))
        references = runtime.repository.list_references(
            runtime.embedder.model_key, "A", active_only=False
        )
        assert len(references) == 2
        for reference in references:
            assert reference.speech_segments, "expected the speech range on the reference"
            start, end = reference.speech_segments[0]
            assert 0.0 <= start < end
    finally:
        runtime.close()


def test_enrollment_uses_total_speech_duration_instead_of_file_count(demo_config, tone_factory):
    demo_config = overlay_config(
        demo_config, enrollment={"min_total_speech_seconds": 0.4, "max_total_speech_seconds": 2.0}
    )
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


def test_enrollment_rejects_speech_below_configured_minimum(demo_config, tone_factory):
    demo_config = overlay_config(
        demo_config, enrollment={"min_total_speech_seconds": 0.6, "max_total_speech_seconds": 1.0}
    )
    runtime = create_services(demo_config)
    try:
        with pytest.raises(EnrollmentValidationError, match="total speech|No usable speech"):
            runtime.enrollment.enroll(
                "A",
                [tone_factory("below-range.wav", 300, duration=0.5)],
            )
    finally:
        runtime.close()


def test_enrollment_truncates_speech_beyond_configured_maximum(demo_config, tone_factory):
    demo_config = overlay_config(
        demo_config, enrollment={"min_total_speech_seconds": 0.1, "max_total_speech_seconds": 0.4}
    )
    runtime = create_services(demo_config)
    try:
        result = runtime.enrollment.enroll(
            "A",
            [tone_factory("beyond-range.wav", 300, duration=0.5)],
        )
        assert result.reference_count == 1
        assert result.speech_duration_seconds == pytest.approx(0.4, abs=1e-6)
    finally:
        runtime.close()


def test_hard_filtering_skips_short_records_and_reads_the_tail(demo_config, tone_factory):
    demo_config = overlay_config(
        demo_config,
        enrollment={
            "hard_filtering": True,
            "hard_filter_min_seconds": 1.0,
            "hard_filter_tail_seconds": 1.0,
        },
    )
    runtime = create_services(demo_config)
    try:
        short = tone_factory("short.wav", 300, duration=0.5)
        long = tone_factory("long.wav", 600, duration=3.0)
        result = runtime.enrollment.enroll("A", [short, long])

        assert any(
            "short.wav" in warning and "below the minimum" in warning for warning in result.warnings
        ), result.warnings
        # Only the surviving recording contributes, and only its last second.
        assert result.reference_count == 1
        assert result.speech_duration_seconds == pytest.approx(1.0)
    finally:
        runtime.close()


def test_hard_filtering_off_leaves_short_records_enrolled(demo_config, tone_factory):
    runtime = create_services(demo_config)
    try:
        result = runtime.enrollment.enroll("A", [tone_factory("short.wav", 300, duration=0.5)])
        assert result.reference_count == 1
        assert result.speech_duration_seconds == pytest.approx(0.5)
        assert result.warnings == []
    finally:
        runtime.close()
