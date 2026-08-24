from speaker_recognition.utils.speaker_ids import (
    generate_unique_speaker_id,
    slugify_speaker_name,
)


def test_slugify_handles_turkish_characters_and_symbols():
    assert slugify_speaker_name("Ali Kaya") == "ali-kaya"
    assert slugify_speaker_name("Çağlar ŞAHİN") == "caglar-sahin"
    assert slugify_speaker_name("  Zeynep/İpek (2) ") == "zeynep-ipek-2"
    assert slugify_speaker_name("Ömer Ümit") == "omer-umit"


def test_slugify_falls_back_to_placeholder_when_empty():
    assert slugify_speaker_name("") == ""
    assert slugify_speaker_name("???***") == ""


def test_generated_ids_are_unique_against_existing_catalog_entries():
    existing = {"ali-kaya-a1b2"}
    counter = iter(["a1b2", "a1b2", "9f8e"])

    candidate = generate_unique_speaker_id(
        "Ali Kaya", lambda value: value in existing, rng=lambda: next(counter)
    )

    assert candidate == "ali-kaya-9f8e"


def test_generation_falls_back_to_counter_after_repeated_collisions():
    candidate = generate_unique_speaker_id(
        "Veli Demir", lambda value: value.endswith("ffff"), rng=lambda: "ffff"
    )

    assert candidate == "veli-demir-0033"
