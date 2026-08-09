import argparse
import json
from pathlib import Path

from speaker_recognition.benchmark.diarization import diarization_error_rate


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate diarization error rate from RTTM files")
    parser.add_argument("reference")
    parser.add_argument("hypothesis")
    args = parser.parse_args()
    print(json.dumps(diarization_error_rate(Path(args.reference), Path(args.hypothesis)), indent=2))


if __name__ == "__main__":
    main()
