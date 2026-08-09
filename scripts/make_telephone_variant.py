import argparse
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate 16k -> 8k -> 16k telephone-band test audio"
    )
    parser.add_argument("input")
    parser.add_argument("output")
    parser.add_argument("--codec", choices=["none", "alaw", "mulaw"], default="none")
    args = parser.parse_args()
    audio, sample_rate = sf.read(args.input, dtype="float32", always_2d=True)
    mono = audio.mean(axis=1)
    if sample_rate != 16000:
        mono = resample_poly(mono, 16000, sample_rate)
    telephone = resample_poly(mono, 1, 2).astype(np.float32)
    if args.codec != "none":
        import audioop

        pcm = (np.clip(telephone, -1, 1) * 32767).astype("<i2").tobytes()
        encoded = audioop.lin2alaw(pcm, 2) if args.codec == "alaw" else audioop.lin2ulaw(pcm, 2)
        decoded = (
            audioop.alaw2lin(encoded, 2) if args.codec == "alaw" else audioop.ulaw2lin(encoded, 2)
        )
        telephone = np.frombuffer(decoded, dtype="<i2").astype(np.float32) / 32768
    restored = resample_poly(telephone, 2, 1).astype(np.float32)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    sf.write(output, restored, 16000, subtype="PCM_16")
    print(
        f"Wrote {output}. The 8 kHz round trip does not restore frequency information "
        "lost during downsampling."
    )


if __name__ == "__main__":
    main()
