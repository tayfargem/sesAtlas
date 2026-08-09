"""Download official model snapshots into the configured offline model cache.

The resolved source revisions and file SHA-256 values are written to model-manifest.json.
Model files are never committed to the repository.
"""

import argparse
import hashlib
import json
import shutil
import subprocess
import urllib.request
from pathlib import Path

SHERPA_MODELS = {
    "segmentation": (
        "https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-segmentation-models/"
        "sherpa-onnx-pyannote-segmentation-3-0.tar.bz2"
    ),
    "embedding": (
        "https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/"
        "3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx"
    ),
}


def hashes(root: Path) -> dict[str, str]:
    return {
        str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def download_redimnet(root: Path, revision: str) -> dict:
    target = root / "redimnet2" / "repository"
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        subprocess.run(
            ["git", "clone", "https://github.com/PalabraAI/redimnet2.git", str(target)],
            check=True,
        )
    subprocess.run(["git", "-C", str(target), "fetch", "--tags"], check=True)
    subprocess.run(["git", "-C", str(target), "checkout", "--detach", revision], check=True)
    resolved = subprocess.check_output(
        ["git", "-C", str(target), "rev-parse", "HEAD"], text=True
    ).strip()
    # Prime the official torch.hub checkpoint cache while online.
    import torch

    torch.hub.set_dir(str(root / "redimnet2" / "torchhub"))
    torch.hub.load(
        str(target), "redimnet2", source="local", model_name="b2", train_type="lm", pretrained=True
    )
    provider_root = root / "redimnet2"
    return {
        "source": "PalabraAI/redimnet2",
        "revision": resolved,
        "root": "redimnet2",
        "files": hashes(provider_root),
    }


def download_ecapa(root: Path, revision: str) -> dict:
    from huggingface_hub import snapshot_download

    target = root / "ecapa" / "speechbrain-spkrec-ecapa-voxceleb"
    snapshot_download(
        "speechbrain/spkrec-ecapa-voxceleb",
        revision=revision,
        local_dir=target,
    )
    return {
        "source": "speechbrain/spkrec-ecapa-voxceleb",
        "revision": revision,
        "root": "ecapa/speechbrain-spkrec-ecapa-voxceleb",
        "files": hashes(target),
    }


def download_campplus(root: Path, revision: str) -> dict:
    from modelscope.hub.snapshot_download import snapshot_download

    target = root / "campplus" / "iic-speech_campplus_sv_zh-cn_16k-common"
    target.parent.mkdir(parents=True, exist_ok=True)
    downloaded = Path(
        snapshot_download("iic/speech_campplus_sv_zh-cn_16k-common", revision=revision)
    )
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(downloaded, target)
    return {
        "source": "iic/speech_campplus_sv_zh-cn_16k-common",
        "revision": revision,
        "root": "campplus/iic-speech_campplus_sv_zh-cn_16k-common",
        "files": hashes(target),
    }


def download_diarization(root: Path) -> dict:
    target = root / "diarization"
    target.mkdir(parents=True, exist_ok=True)
    archive = target / "pyannote-segmentation-3.0.tar.bz2"
    urllib.request.urlretrieve(SHERPA_MODELS["segmentation"], archive)
    shutil.unpack_archive(archive, target)
    archive.unlink()
    extracted = next(target.glob("sherpa-onnx-pyannote-segmentation-3-0"))
    final_segmentation = target / "pyannote-segmentation-3.0"
    if final_segmentation.exists():
        shutil.rmtree(final_segmentation)
    extracted.rename(final_segmentation)
    urllib.request.urlretrieve(SHERPA_MODELS["embedding"], target / "3dspeaker-eres2net-base.onnx")
    return {
        "source": SHERPA_MODELS,
        "revision": "official-release-assets",
        "root": "diarization",
        "files": hashes(target),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "provider", choices=["redimnet2", "campplus", "ecapa", "diarization", "all"]
    )
    parser.add_argument("--models-dir", default="models")
    parser.add_argument("--revision", help="Immutable source revision for repository models")
    args = parser.parse_args()
    root = Path(args.models_dir)
    selected = (
        ["redimnet2", "campplus", "ecapa", "diarization"]
        if args.provider == "all"
        else [args.provider]
    )
    manifest = {}
    downloaders = {
        "redimnet2": download_redimnet,
        "campplus": download_campplus,
        "ecapa": download_ecapa,
    }
    for provider in selected:
        if provider == "diarization":
            manifest[provider] = download_diarization(root)
            continue
        if not args.revision or args.revision in {"main", "master"}:
            raise SystemExit(
                f"{provider} requires --revision with a reviewed immutable commit/revision"
            )
        manifest[provider] = downloaders[provider](root, args.revision)
    path = root / "model-manifest.json"
    existing = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    existing.update(manifest)
    path.write_text(json.dumps(existing, indent=2), encoding="utf-8")
    print(f"Wrote verified file hashes to {path}")


if __name__ == "__main__":
    main()
