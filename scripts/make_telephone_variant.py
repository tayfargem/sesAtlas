import argparse
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly


def make_telephone_variant(input_path: str | Path, output_path: str | Path, codec: str) -> None:
    audio, sample_rate = sf.read(input_path, dtype="float32", always_2d=True)
    mono = audio.mean(axis=1)
    if sample_rate != 16000:
        mono = resample_poly(mono, 16000, sample_rate)
    telephone = resample_poly(mono, 1, 2).astype(np.float32)
    if codec != "none":
        from speaker_recognition.utils.g711 import alaw2lin, lin2alaw, lin2ulaw, ulaw2lin

        pcm = (np.clip(telephone, -1, 1) * 32767).astype("<i2")
        encoded = lin2alaw(pcm) if codec == "alaw" else lin2ulaw(pcm)
        decoded = alaw2lin(encoded) if codec == "alaw" else ulaw2lin(encoded)
        telephone = decoded.astype(np.float32) / 32768
    restored = resample_poly(telephone, 2, 1).astype(np.float32)
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    sf.write(output, restored, 16000, subtype="PCM_16")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate 16k -> 8k -> 16k telephone-band test audio"
    )
    parser.add_argument("input")
    parser.add_argument("output")
    parser.add_argument("--codec", choices=["none", "alaw", "mulaw"], default="none")
    args = parser.parse_args()
    output = Path(args.output)
    make_telephone_variant(args.input, output, args.codec)
    print(
        f"Wrote {output}. The 8 kHz round trip does not restore frequency information "
        "lost during downsampling."
    )


if __name__ == "__main__":
    main()
