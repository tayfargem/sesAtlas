# ruff: noqa: E501
"""Download a small, fixed CREMA-D smoke set and create G.711 telephone variants."""

import argparse
import csv
import hashlib
import urllib.request
from pathlib import Path

from make_telephone_variant import make_telephone_variant

BASE_URL = (
    "https://media.githubusercontent.com/media/CheyneyComputerScience/CREMA-D/master/AudioWAV"
)

SAMPLES = {
    "1001_DFA_ANG_XX.wav": (
        "angry",
        "C6F94B2592487C7556BD86DF7DF6E8F4420D1B9C11414AEEC9D8E5E640B51495",
    ),
    "1001_DFA_DIS_XX.wav": (
        "disgusted",
        "C992E624C48A6119B5635EF7B606AEA28D45D02C397B9BD85F7E5A2C2656AC65",
    ),
    "1001_DFA_FEA_XX.wav": (
        "fearful",
        "CC84AA476B106F71364C079AC3CF08448D2BC0B5AC79DEB7EC10CBE69C19D74C",
    ),
    "1001_DFA_HAP_XX.wav": (
        "happy",
        "91D63D7A792A37B2FF8AC6267D3E5364BC1B10D5B0E0BE288C0AF0534D4FDAE5",
    ),
    "1001_DFA_NEU_XX.wav": (
        "neutral",
        "95E32BD83C449D26AFB653C5451FA0389A83B1245C24385778CD02A18CB50CB6",
    ),
    "1001_DFA_SAD_XX.wav": (
        "sad",
        "C75F74E03AE5783830733519C806C85996CA0BD833E17B535F8830166BC002E9",
    ),
    "1002_DFA_ANG_XX.wav": (
        "angry",
        "31EDA0C90EBD72B7F311AB3B980258C6D094E08BE96DA3D15FBD6A7E19FF91D8",
    ),
    "1002_DFA_DIS_XX.wav": (
        "disgusted",
        "3A398B799E48B8564AD1733EF2845EF898376D5CE7F86167AA3F4205C590498E",
    ),
    "1002_DFA_FEA_XX.wav": (
        "fearful",
        "C4446BD1082E27EE04DCF45432B1CFFC8BAF5840D851D7F3FD2F3C9D2C04BE98",
    ),
    "1002_DFA_HAP_XX.wav": (
        "happy",
        "F94A5F827691550AA0AFAF5415E28E281C2BEEB413245326AA650446DD0D7289",
    ),
    "1002_DFA_NEU_XX.wav": (
        "neutral",
        "3EE31D38D8E2A3216975505FE111FAEF333B02ADFE508D0567AE4D31B9911799",
    ),
    "1002_DFA_SAD_XX.wav": (
        "sad",
        "C875B32F45BA7C98B048985321E75A6D3EAC2D5E3D0BECA5AEE1EB0C79C0B12C",
    ),
}


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default="data/ser-smoke")
    args = parser.parse_args()
    root = Path(args.output).resolve()
    source = root / "source"
    source.mkdir(parents=True, exist_ok=True)
    rows = []
    for filename, (label, expected_hash) in SAMPLES.items():
        clean = source / filename
        if not clean.is_file() or _sha256(clean) != expected_hash:
            print(f"Downloading {filename}")
            urllib.request.urlretrieve(f"{BASE_URL}/{filename}", clean)
        observed = _sha256(clean)
        if observed != expected_hash:
            clean.unlink(missing_ok=True)
            raise SystemExit(f"Checksum mismatch for {filename}: {observed}")
        speaker_id = filename.split("_", 1)[0]
        rows.append((clean, label, speaker_id, "clean"))
        for codec in ("alaw", "mulaw"):
            variant = root / codec / filename
            make_telephone_variant(clean, variant, codec)
            rows.append((variant, label, speaker_id, codec))
    manifest = root / "manifest.csv"
    with manifest.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["path", "label", "speaker_id", "condition"])
        for path, label, speaker_id, condition in rows:
            writer.writerow([path.relative_to(root), label, speaker_id, condition])
    print(f"Prepared {len(rows)} rows under {root}")
    print("CREMA-D source/license: https://github.com/CheyneyComputerScience/CREMA-D")


if __name__ == "__main__":
    main()
