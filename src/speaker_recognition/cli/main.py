import argparse
import json
from pathlib import Path
from typing import Any

import numpy as np

from speaker_recognition.api.app import processing_payload, serialize
from speaker_recognition.benchmark.comparison import compare_models
from speaker_recognition.benchmark.emotion import run_emotion_benchmark
from speaker_recognition.benchmark.runner import run_benchmark, run_scaling_benchmark
from speaker_recognition.config import load_config
from speaker_recognition.enrollment import (
    analyze_gsm_folder,
    analyze_named_gsm_folder,
    enroll_batch,
    entries_from_directory,
    entries_from_external_mapping,
    entries_from_gsm_directory,
    entries_from_manifest,
    register_gsm_recordings_split,
    serialize_gsm_report,
    write_gsm_csv_report,
)
from speaker_recognition.enrollment.batch import AUDIO_EXTENSIONS
from speaker_recognition.pipeline import create_services


def _print(value) -> None:
    print(json.dumps(serialize(value), indent=2, ensure_ascii=False))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="speaker-recognition")
    parser.add_argument("--config", default="config/base.yaml")
    parser.add_argument(
        "--set",
        dest="overrides",
        action="append",
        default=None,
        help="Override config as dotted key=value (e.g. --set app.mode=benchmark)",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    enroll = sub.add_parser("enroll")
    enroll.add_argument("--speaker-id", required=True)
    enroll.add_argument("--display-name")
    enroll.add_argument("files", nargs="+")
    enroll_batch_parser = sub.add_parser("enroll-batch")
    batch_source = enroll_batch_parser.add_mutually_exclusive_group(required=True)
    batch_source.add_argument(
        "--directory",
        help="Root directory containing one subdirectory per speaker ID",
    )
    batch_source.add_argument(
        "--manifest",
        help="CSV file with speaker_id,path and optional display_name columns",
    )
    batch_source.add_argument(
        "--recordings-manifest",
        help="CSV with recording_id,path; requires --identity-mapping",
    )
    enroll_batch_parser.add_argument(
        "--identity-mapping",
        help="CSV with recording_id,channel_index,speaker_id",
    )
    enroll_batch_parser.add_argument("--fixed-channel-index", type=int)
    enroll_batch_parser.add_argument(
        "--output",
        default="reports/enrollment-batch.json",
        help="JSON result report path",
    )
    register_recording = sub.add_parser(
        "register-recording",
        help="Register every diarized speaker of a recording (or a folder of recordings)",
    )
    register_recording.add_argument(
        "--recording-id",
        help="Override the recording id used for a single file (default: file stem)",
    )
    register_recording.add_argument("--display-name")
    register_recording.add_argument(
        "--output",
        default="reports/registration.json",
        help="JSON result report path",
    )
    register_recording.add_argument("files", nargs="+")
    analyze_gsm = sub.add_parser(
        "analyze-gsm",
        help="Categorize GSM recordings (channel sides or filename direction terms)",
    )
    analyze_gsm.add_argument(
        "--directory",
        required=True,
        help="Root directory containing one subdirectory per phone number",
    )
    analyze_gsm.add_argument(
        "--output",
        default="reports/gsm-analysis.csv",
        help="CSV categorization report path",
    )
    analyze_gsm.add_argument(
        "--use-channel-sides",
        action="store_true",
        help="Use legacy left/right channel analysis instead of filename direction terms",
    )
    enroll_gsm = sub.add_parser(
        "enroll-gsm",
        help="Enroll customer and call-center speakers from a GSM phone-number folder",
    )
    enroll_gsm.add_argument(
        "--directory",
        required=True,
        help="Root directory containing one subdirectory per phone number",
    )
    enroll_gsm.add_argument(
        "--output",
        default="reports/gsm-enrollment.json",
        help="JSON result report path",
    )
    enroll_gsm.add_argument(
        "--use-channel-sides",
        action="store_true",
        help="Use legacy left/right channel analysis instead of filename direction terms",
    )
    enroll_gsm.add_argument(
        "--extract-roles",
        default=None,
        help="Comma-separated roles to enroll (default: customer; add cc for call center)",
    )
    enroll_gsm.add_argument(
        "--split",
        action="store_true",
        help="Register each recording's diarized speakers instead of stereo-side roles",
    )
    for command in ("identify", "diarize", "process", "emotion"):
        item = sub.add_parser(command)
        item.add_argument("file")
    verify = sub.add_parser("verify")
    verify.add_argument("--speaker-id", required=True)
    verify.add_argument("file")
    embed = sub.add_parser("embed")
    embed.add_argument("file")
    embed.add_argument("--output", required=True)
    sub.add_parser("rebuild-index")
    benchmark = sub.add_parser("benchmark")
    benchmark.add_argument("--manifest", required=True)
    benchmark.add_argument("--enrollment-manifest")
    benchmark.add_argument("--output", default="reports/benchmark.json")
    benchmark.add_argument("--csv-output", default="reports/benchmark.csv")
    benchmark.add_argument(
        "--scales",
        help="Comma-separated repeated-file counts, e.g. 1,10,50,100,250,500,1000",
    )
    ser_benchmark = sub.add_parser("ser-benchmark")
    ser_benchmark.add_argument("--manifest", required=True)
    ser_benchmark.add_argument("--output", default="reports/ser-benchmark.json")
    return parser


def _extract_dotted_overrides(argv: list[str]) -> tuple[list[str], list[str]]:
    """Pre-extract --dotted sugar before argparse sees them as unknown.

    Only tokens whose *key* (the text before ``=``) contains a dot are treated
    as config overrides; ordinary flags keep their dot in the value
    (``--config=config/base.yaml``, ``--output=reports/x.json``) and stay visible
    to argparse.
    """
    filtered: list[str] = []
    dotted: list[str] = []
    index = 0
    while index < len(argv):
        token = argv[index]
        if token.startswith("--") and "." in token[2:].split("=", 1)[0]:
            if "=" in token:
                key, value = token[2:].split("=", 1)
                dotted.append(f"{key}={value}")
                index += 1
            else:
                key = token[2:]
                if index + 1 >= len(argv) or argv[index + 1].startswith("--"):
                    raise SystemExit(f"Override {token} requires a value")
                dotted.append(f"{key}={argv[index + 1]}")
                index += 2
        else:
            filtered.append(token)
            index += 1
    return filtered, dotted


def _collect_overrides(args: argparse.Namespace, dotted: list[str]) -> list[str]:
    base: list[str] = list(getattr(args, "overrides", None) or [])
    return base + dotted


def _parse_scales(value: str | None) -> list[int]:
    scales = [int(item) for item in (value or "").split(",") if item.strip()]
    if not scales:
        raise SystemExit("--scales must be a non-empty comma-separated list of file counts")
    return scales


def main(argv: list[str] | None = None) -> int:
    import sys as _sys

    raw_argv = list(argv) if argv is not None else list(_sys.argv[1:])
    filtered_argv, dotted = _extract_dotted_overrides(raw_argv)
    parser = build_parser()
    args = parser.parse_args(filtered_argv)
    overrides = _collect_overrides(args, dotted)
    config = load_config(args.config, overrides if overrides else None)
    batch_entries = None
    batch_source = None
    if args.command == "enroll-batch":
        batch_source = args.directory or args.manifest or args.recordings_manifest
        if args.directory:
            batch_entries = entries_from_directory(args.directory, args.fixed_channel_index)
        elif args.manifest:
            batch_entries = entries_from_manifest(args.manifest, args.fixed_channel_index)
        else:
            if not args.identity_mapping:
                raise SystemExit("--recordings-manifest requires --identity-mapping")
            batch_entries = entries_from_external_mapping(
                args.recordings_manifest, args.identity_mapping
            )
    runtime = create_services(config)
    runtime_closed = False
    try:
        if args.command == "enroll":
            _print(runtime.enrollment.enroll(args.speaker_id, args.files, args.display_name))
        elif args.command == "enroll-batch":
            assert batch_entries is not None and batch_source is not None
            batch_report = enroll_batch(runtime.enrollment, batch_entries, batch_source)
            output = Path(args.output)
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(
                json.dumps(serialize(batch_report), indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            _print(batch_report)
            return 2 if batch_report.failed_count else 0
        elif args.command == "register-recording":
            reports: list[dict[str, Any]] = []
            for item in args.files:
                source = Path(item)
                if source.is_dir():
                    audio_files = sorted(
                        path
                        for path in source.rglob("*")
                        if path.is_file() and path.suffix.lower() in AUDIO_EXTENSIONS
                    )
                    if not audio_files:
                        print(
                            f"warning: no audio files under {source}",
                            file=_sys.stderr,
                        )
                        continue
                    for audio_path in audio_files:
                        reports.append(
                            serialize(
                                runtime.enrollment.enroll_recording(
                                    audio_path.stem,
                                    audio_path,
                                    rebuild_index=False,
                                )
                            )
                        )
                else:
                    recording_id = (args.recording_id or "").strip() or source.stem
                    reports.append(
                        serialize(
                            runtime.enrollment.enroll_recording(
                                recording_id,
                                source,
                                display_name=args.display_name,
                                rebuild_index=False,
                            )
                        )
                    )
            if reports:
                runtime.enrollment.rebuild_search_index()
            output = Path(args.output)
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(json.dumps(reports, indent=2, ensure_ascii=False), encoding="utf-8")
            _print(reports)
        elif args.command == "analyze-gsm":
            enrollment_config = config.enrollment
            use_channel_sides = args.use_channel_sides or enrollment_config.gsm_use_channel_sides
            gsm_report = (
                analyze_gsm_folder(
                    args.directory,
                    preprocessor=runtime.enrollment.preprocessor,
                    vad=runtime.enrollment.vad,
                    max_correlation=enrollment_config.gsm_max_correlation,
                    min_energy=enrollment_config.gsm_min_channel_energy,
                )
                if use_channel_sides
                else analyze_named_gsm_folder(args.directory)
            )
            csv_output = write_gsm_csv_report(gsm_report, args.output)
            _print({**serialize_gsm_report(gsm_report), "csvOutput": str(csv_output)})
        elif args.command == "enroll-gsm":
            if args.split:
                split_reports = register_gsm_recordings_split(args.directory, runtime.enrollment)
                output = Path(args.output)
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(
                    json.dumps(serialize(split_reports), indent=2, ensure_ascii=False),
                    encoding="utf-8",
                )
                _print(split_reports)
                return 0
            enrollment_config = config.enrollment
            use_channel_sides = args.use_channel_sides or enrollment_config.gsm_use_channel_sides
            extract_roles = (
                [role.strip() for role in args.extract_roles.split(",") if role.strip()]
                if args.extract_roles
                else enrollment_config.gsm_extract_roles
            )
            gsm_entries = entries_from_gsm_directory(
                args.directory,
                preprocessor=runtime.enrollment.preprocessor,
                vad=runtime.enrollment.vad,
                use_channel_sides=use_channel_sides,
                extract_roles=extract_roles,
                max_correlation=enrollment_config.gsm_max_correlation,
                min_energy=enrollment_config.gsm_min_channel_energy,
                customer_label=enrollment_config.gsm_customer_label,
                cc_label=enrollment_config.gsm_cc_label,
            )
            batch_report = enroll_batch(runtime.enrollment, gsm_entries, args.directory)
            output = Path(args.output)
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(
                json.dumps(serialize(batch_report), indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            _print(batch_report)
            return 2 if batch_report.failed_count else 0
        elif args.command == "identify":
            result = runtime.pipeline.process(args.file)
            if len(result.speakers) != 1:
                raise SystemExit("identify requires one speaker; use process")
            _print(result.speakers[0])
        elif args.command == "verify":
            _print(runtime.pipeline.verify(args.file, args.speaker_id))
        elif args.command == "diarize":
            _print({"segments": runtime.pipeline.diarize(args.file)})
        elif args.command == "process":
            emotion = runtime.emotion.analyze_audio(args.file) if runtime.emotion else None
            _print(processing_payload(runtime.pipeline.process(args.file), emotion))
        elif args.command == "emotion":
            if runtime.emotion is None:
                raise SystemExit("Emotion analysis is disabled by configuration")
            _print(runtime.emotion.analyze_audio(args.file))
        elif args.command == "embed":
            vector = runtime.pipeline.embed_file(args.file)
            output = Path(args.output)
            output.parent.mkdir(parents=True, exist_ok=True)
            np.save(output, vector)
            _print(
                {
                    "output": str(output),
                    "dimension": vector.size,
                    "model": runtime.embedder.model_key,
                }
            )
        elif args.command == "rebuild-index":
            runtime.enrollment.rebuild_search_index()
            profiles = runtime.repository.list_profiles(runtime.embedder.model_key)
            references = runtime.repository.list_references(runtime.embedder.model_key)
            _print(
                {
                    "status": "REBUILT",
                    "vectorCount": len(profiles),
                    "referenceVectorCount": len(references),
                }
            )
        elif args.command == "benchmark":
            if args.enrollment_manifest:
                runtime.close()
                runtime_closed = True
                report = compare_models(config, Path(args.enrollment_manifest), Path(args.manifest))
            else:
                report = (
                    run_scaling_benchmark(runtime, Path(args.manifest), _parse_scales(args.scales))
                    if args.scales
                    else run_benchmark(runtime, Path(args.manifest))
                )
            output = Path(args.output)
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(json.dumps(report, indent=2), encoding="utf-8")
            import csv

            rows = report.get("models", report.get("scales", [report]))
            csv_output = Path(args.csv_output)
            csv_output.parent.mkdir(parents=True, exist_ok=True)
            with csv_output.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=list(rows[0]) if rows else [])
                if rows:
                    writer.writeheader()
                    writer.writerows(rows)
            _print(report)
        elif args.command == "ser-benchmark":
            if runtime.emotion is None:
                raise SystemExit("Emotion analysis is disabled by configuration")
            report = run_emotion_benchmark(runtime.emotion, config, Path(args.manifest))
            output = Path(args.output)
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
            _print(report)
    finally:
        if not runtime_closed:
            runtime.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
