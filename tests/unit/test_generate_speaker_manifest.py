import csv
import subprocess
import sys
from pathlib import Path

from scripts.generate_speaker_manifest import load_prompt_texts
from speaker_recognition.data_sources import compile_speaker_pattern

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "generate_speaker_manifest.py"


def test_resolve_speaker_id_extracts_first_segment_and_ignores_mismatches():
    pattern = compile_speaker_pattern(r"^([^-]+)-\d{8}-[^-]+$")

    assert pattern is not None
    assert pattern.match("5Forward-20140616-bpk").group(1) == "5Forward"
    assert pattern.match("anonymous-20110307-hfv").group(1) == "anonymous"
    assert pattern.match("TR-anonymous-20170211-ccr") is None
    assert pattern.match("loose-folder") is None


def _make_dataset(root: Path) -> None:
    for name in ("aliperk-20150308-yyz", "aliperk-20150309-aab", "TR-x-20170211-ccr"):
        session = root / name
        (session / "wav").mkdir(parents=True)
        (session / "wav" / "tr-0001.wav").write_bytes(b"fake")
        (session / "etc").mkdir()
        (session / "etc" / "prompts-original").write_text(
            "tr-0001 Merhaba dünya.\ntr-9999 eşleşmeyen\n", encoding="utf-8"
        )


def test_collect_speakers_groups_unique_speakers_and_reports_ignored(tmp_path):
    from speaker_recognition.data_sources import collect_speakers

    root = tmp_path / "dataset"
    _make_dataset(root)

    groups, ignored = collect_speakers(
        root, compile_speaker_pattern(r"^([^-]+)-\d{8}-[^-]+$")
    )

    assert ignored == ["TR-x-20170211-ccr"]
    assert sorted(groups) == ["aliperk"]
    assert len(groups["aliperk"]) == 2


def test_load_prompt_texts_maps_lowercase_stems(tmp_path):
    session = tmp_path / "session"
    (session / "etc").mkdir(parents=True)
    (session / "etc" / "prompts-original").write_text(
        "TR-0007 Büyük TEST.\n", encoding="utf-8"
    )

    assert load_prompt_texts(session) == {"tr-0007": "Büyük TEST."}
    assert load_prompt_texts(tmp_path / "missing") == {}


def test_main_writes_three_compatible_csv_files(tmp_path, tone_factory):
    root = tmp_path / "voxforge"
    _make_dataset(root)
    # replace fake bytes with real readable audio so nothing else is required
    for wav in root.rglob("tr-0001.wav"):
        wav.write_bytes(b"")
        tone_factory(wav.name, 300).replace(wav)
    output_dir = tmp_path / "manifests"

    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--root",
            str(root),
            "--output-dir",
            str(output_dir),
            "--name",
            "demo",
        ],
        capture_output=True,
        text=True,
        check=True,
    )

    assert "Unique speakers : 1" in result.stdout
    assert "TR-x-20170211-ccr" in result.stdout

    with (output_dir / "demo.csv").open(encoding="utf-8", newline="") as handle:
        benchmark_rows = list(csv.DictReader(handle))
    assert {row["speaker_id"] for row in benchmark_rows} == {"aliperk"}
    assert all(row["is_known"] == "true" for row in benchmark_rows)

    with (output_dir / "demo-enrollment.csv").open(encoding="utf-8", newline="") as handle:
        enrollment_rows = list(csv.DictReader(handle))
    assert set(enrollment_rows[0]) == {"speaker_id", "path", "display_name"}

    with (output_dir / "demo-recordings.csv").open(encoding="utf-8", newline="") as handle:
        recording_rows = list(csv.DictReader(handle))
    assert recording_rows[0]["text"] == "Merhaba dünya."
