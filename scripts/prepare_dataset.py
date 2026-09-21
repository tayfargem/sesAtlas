import argparse
import csv
import itertools
import random
from pathlib import Path

from speaker_recognition.audio import AudioPreprocessor, load_audio
from speaker_recognition.config import load_config
from speaker_recognition.vad import create_vad

AUDIO_EXTENSIONS = {".flac", ".wav"}


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _audio_files(speaker_dir: Path) -> list[Path]:
    return sorted(
        path
        for path in speaker_dir.rglob("*")
        if path.is_file() and path.suffix.lower() in AUDIO_EXTENSIONS
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Create deterministic enrollment, known/unknown test and calibration manifests "
            "from a local speaker_id/audio-file directory tree"
        )
    )
    parser.add_argument("source", help="Local root containing one directory per speaker")
    parser.add_argument("--config", default="config/base.yaml")
    parser.add_argument(
        "--set",
        dest="overrides",
        action="append",
        default=None,
        help="Override config key=value (dot notation, comma-separated lists)",
    )
    parser.add_argument("--enrollment-output", default="data/manifests/enrollment.csv")
    parser.add_argument("--test-output", default="data/manifests/test.csv")
    parser.add_argument("--trials-output", default="data/manifests/trials.csv")
    parser.add_argument("--known-speakers", type=int, default=20)
    parser.add_argument("--unknown-speakers", type=int, default=8)
    parser.add_argument("--enrollment-files", type=int, default=3)
    parser.add_argument("--test-files", type=int, default=5)
    parser.add_argument(
        "--all-test-files",
        action="store_true",
        help=(
            "Use every non-enrollment file from known speakers and every file from "
            "unknown speakers in the test manifest"
        ),
    )
    parser.add_argument("--trials-per-speaker", type=int, default=5)
    parser.add_argument("--seed", type=int, default=2026)
    args, unknown = parser.parse_known_args()
    extra_overrides: list[str] = list(getattr(args, "overrides", None) or [])
    idx = 0
    while idx < len(unknown):
        token = unknown[idx]
        if token.startswith("--") and "." in token:
            if "=" in token:
                extra_overrides.append(f"{token[2:].split('=', 1)[0]}={token.split('=', 1)[1]}")
                idx += 1
            else:
                if idx + 1 >= len(unknown) or unknown[idx + 1].startswith("--"):
                    raise SystemExit(f"Override {token} requires a value")
                extra_overrides.append(f"{token[2:]}={unknown[idx + 1]}")
                idx += 2
        else:
            parser.error(f"unrecognized arguments: {' '.join(unknown[idx:])}")

    source = Path(args.source).resolve()
    if not source.is_dir():
        raise SystemExit(f"Source directory does not exist: {source}")
    if (
        min(
            args.known_speakers,
            args.unknown_speakers,
            args.enrollment_files,
            args.test_files,
            args.trials_per_speaker,
        )
        < 1
    ):
        raise SystemExit("Speaker and file counts must all be positive")

    minimum_known_files = (
        args.enrollment_files + 1
        if args.all_test_files
        else args.enrollment_files + max(args.test_files, 2)
    )
    speakers: list[tuple[str, list[Path]]] = []
    for speaker_dir in sorted(item for item in source.iterdir() if item.is_dir()):
        files = _audio_files(speaker_dir)
        if len(files) >= minimum_known_files:
            speakers.append((speaker_dir.name, files))

    requested = args.known_speakers + args.unknown_speakers
    if len(speakers) < requested:
        raise SystemExit(
            f"Need {requested} eligible speakers but found {len(speakers)} under {source}"
        )

    rng = random.Random(args.seed)
    rng.shuffle(speakers)

    config = load_config(args.config, extra_overrides if extra_overrides else None)
    preprocessor = AudioPreprocessor(config.audio)
    vad = create_vad(config.vad)
    speech_cache: dict[Path, float] = {}

    def speech_seconds(path: Path) -> float:
        if path not in speech_cache:
            try:
                audio = preprocessor.preprocess(load_audio(path))
                streams = preprocessor.streams(audio)
                speech_cache[path] = (
                    sum(item.duration_seconds for item in vad.detect(streams[0]))
                    if len(streams) == 1
                    else 0.0
                )
            except Exception:
                speech_cache[path] = 0.0
        return speech_cache[path]

    def select_usable(
        files: list[Path], count: int, minimum_speech: float, excluded: set[Path] | None = None
    ) -> list[Path]:
        selected: list[Path] = []
        excluded = excluded or set()
        for path in files:
            if path not in excluded and speech_seconds(path) >= minimum_speech:
                selected.append(path)
                if len(selected) == count:
                    break
        return selected

    known: list[tuple[str, list[Path], list[Path]]] = []
    remaining: list[tuple[str, list[Path]]] = []
    for speaker_id, source_files in speakers:
        files = source_files.copy()
        rng.shuffle(files)
        if len(known) == args.known_speakers:
            remaining.append((speaker_id, files))
            continue
        enrollment = select_usable(
            files,
            args.enrollment_files,
            max(
                config.embedding.min_segment_seconds,
                config.enrollment.min_total_speech_seconds / args.enrollment_files,
            ),
        )
        selected = set(enrollment)
        tests = (
            [path for path in files if path not in selected]
            if args.all_test_files
            else select_usable(
                files,
                args.test_files,
                config.embedding.min_segment_seconds,
                selected,
            )
        )
        required_test_files = 1 if args.all_test_files else args.test_files
        if len(enrollment) < args.enrollment_files or len(tests) < required_test_files:
            remaining.append((speaker_id, files))
            continue
        known.append((speaker_id, enrollment, tests))

    if len(known) < args.known_speakers:
        raise SystemExit(
            f"Need {args.known_speakers} VAD-eligible known speakers but found {len(known)}"
        )

    unknown: list[tuple[str, list[Path]]] = []
    for speaker_id, files in remaining:
        tests = (
            files
            if args.all_test_files
            else select_usable(files, args.test_files, config.embedding.min_segment_seconds)
        )
        required_test_files = 1 if args.all_test_files else args.test_files
        if len(tests) >= required_test_files:
            unknown.append((speaker_id, tests))
        if len(unknown) == args.unknown_speakers:
            break
    if len(unknown) < args.unknown_speakers:
        raise SystemExit(
            f"Need {args.unknown_speakers} VAD-eligible unknown speakers but found {len(unknown)}"
        )

    enrollment_rows: list[dict[str, str]] = []
    test_rows: list[dict[str, str]] = []
    known_tests: dict[str, list[Path]] = {}

    for speaker_id, enrollment, tests in known:
        known_tests[speaker_id] = tests
        enrollment_rows.extend(
            {
                "speaker_id": speaker_id,
                "path": str(path),
                "display_name": f"Speaker {speaker_id}",
            }
            for path in enrollment
        )
        test_rows.extend(
            {"speaker_id": speaker_id, "path": str(path), "split": "test", "is_known": "true"}
            for path in tests
        )

    for speaker_id, tests in unknown:
        test_rows.extend(
            {"speaker_id": speaker_id, "path": str(path), "split": "test", "is_known": "false"}
            for path in tests
        )

    trial_rows: list[dict[str, str]] = []
    known_ids = list(known_tests)
    for index, speaker_id in enumerate(known_ids):
        tests = known_tests[speaker_id]
        same_pairs = list(itertools.combinations(tests, 2))[: args.trials_per_speaker]
        trial_rows.extend(
            {"left_path": str(left), "right_path": str(right), "is_same": "true"}
            for left, right in same_pairs
        )
        other_tests = known_tests[known_ids[(index + 1) % len(known_ids)]]
        trial_rows.extend(
            {
                "left_path": str(tests[pair_index % len(tests)]),
                "right_path": str(other_tests[pair_index % len(other_tests)]),
                "is_same": "false",
            }
            for pair_index in range(args.trials_per_speaker)
        )

    _write_csv(
        Path(args.enrollment_output),
        ["speaker_id", "path", "display_name"],
        enrollment_rows,
    )
    _write_csv(
        Path(args.test_output),
        ["speaker_id", "path", "split", "is_known"],
        test_rows,
    )
    _write_csv(
        Path(args.trials_output),
        ["left_path", "right_path", "is_same"],
        trial_rows,
    )
    print(
        f"Prepared {len(known)} known and {len(unknown)} unknown speakers: "
        f"{len(enrollment_rows)} enrollment, {len(test_rows)} test, "
        f"{len(trial_rows)} trial rows"
    )


if __name__ == "__main__":
    main()
