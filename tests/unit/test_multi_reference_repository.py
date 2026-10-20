import numpy as np

from sa_speaker.persistence import SpeakerRepository


def test_reference_dedupe_and_quality_diversity_selection(tmp_path):
    repository = SpeakerRepository(tmp_path / "references.sqlite")
    try:
        vectors = [
            np.array([1.0, 0.0], dtype=np.float32),
            np.array([0.99, 0.01], dtype=np.float32),
            np.array([0.0, 1.0], dtype=np.float32),
        ]
        inserted = []
        for index, (vector, quality) in enumerate(
            zip(vectors, [1.0, 0.9, 0.8], strict=True), start=1
        ):
            _, added = repository.add_reference(
                "A",
                None,
                "model",
                vector,
                audio_sha256=f"hash-{index}",
                source_name=f"{index}.wav",
                recording_id=f"call-{index}",
                channel_index=0,
                speech_duration_seconds=3.0,
                vad_activity_ratio=0.8,
                clipping_ratio=0.0,
                quality_score=quality,
            )
            inserted.append(added)
        _, duplicate = repository.add_reference(
            "A",
            None,
            "model",
            vectors[0],
            audio_sha256="hash-1",
            source_name="duplicate.wav",
            recording_id="call-1",
            channel_index=0,
            speech_duration_seconds=3.0,
            vad_activity_ratio=0.8,
            clipping_ratio=0.0,
            quality_score=1.0,
        )

        profile = repository.select_active_references(
            "A", "model", limit=2, quality_weight=0.75, diversity_weight=0.25
        )
        active = repository.list_references("model", "A", active_only=True)

        assert inserted == [True, True, True]
        assert duplicate is False
        assert profile.reference_count == 2
        assert {item.audio_sha256 for item in active} == {"hash-1", "hash-3"}
        assert len(repository.list_references("model", "A", active_only=False)) == 3
    finally:
        repository.close()
