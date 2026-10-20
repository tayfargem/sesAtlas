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

from model_catalog import DEFAULT_REVISIONS, MODEL_PROVIDERS, SER_PROVIDERS, TTS_PROVIDERS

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


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def hashes(root: Path) -> dict[str, str]:
    return {
        str(path.relative_to(root)): sha256_file(path)
        for path in sorted(root.rglob("*"))
        if path.is_file()
        and ".cache" not in path.relative_to(root).parts
        and "__pycache__" not in path.relative_to(root).parts
        and path.suffix.lower() not in {".pyc", ".pyo"}
    }


def is_verified_install(
    models_root: Path, provider: str, revision: str, manifest: dict[str, dict]
) -> bool:
    """Return true only when every recorded artifact still has its recorded checksum."""
    entry = manifest.get(provider)
    if not entry or entry.get("revision") != revision or not entry.get("files"):
        return False
    provider_root = models_root / str(entry.get("root", ""))
    if not provider_root.is_dir():
        return False
    for relative_path, expected_hash in entry["files"].items():
        artifact = provider_root / relative_path
        if not artifact.is_file():
            return False
        if sha256_file(artifact) != expected_hash:
            return False
    return True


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


def download_emotion2vec(root: Path, model_name: str, revision: str) -> dict:
    from huggingface_hub import snapshot_download

    repository = f"emotion2vec/{model_name}"
    target = root / "emotion2vec" / model_name
    snapshot_download(repository, revision=revision, local_dir=target)
    return {
        "source": repository,
        "revision": revision,
        "root": f"emotion2vec/{model_name}",
        "files": hashes(target),
    }


ANTALIA_REPOSITORY = "cloud0day3/antalia-mini"
# Only the fp32 release files the bundled package reads, plus the licence and
# card. The fp16 variants are deliberately not fetched.
ANTALIA_ALLOW_PATTERNS = (
    "config.json",
    "acoustic.safetensors",
    "vocoder.safetensors",
    "LICENSE",
    "NOTICE",
    "README.md",
)


def download_antalia_mini(root: Path, revision: str) -> dict:
    from huggingface_hub import snapshot_download

    target = root / "antalia_mini" / "release"
    snapshot_download(
        ANTALIA_REPOSITORY,
        revision=revision,
        local_dir=target,
        allow_patterns=list(ANTALIA_ALLOW_PATTERNS),
    )
    # The release records each weight file's SHA-256 in config.json; re-check the
    # downloaded weights against it so a truncated or substituted file fails here
    # rather than at first synthesis.
    config = json.loads((target / "config.json").read_text(encoding="utf-8"))
    for name, meta in config.get("files", {}).items():
        artifact = target / name
        if not artifact.is_file():
            continue
        expected = meta.get("sha256")
        if expected and sha256_file(artifact) != expected:
            raise ValueError(f"{artifact}: checksum mismatch against config.json")
    return {
        "source": ANTALIA_REPOSITORY,
        "revision": revision,
        "root": "antalia_mini/release",
        "files": hashes(target),
    }


FIRERED_VAD_REPOSITORY = "FireRedTeam/FireRedVAD"
# Only the non-streaming VAD snapshot the backend reads (cmvn.ark + model.pth.tar);
# the Stream-VAD and AED variants stay on the hub.
FIRERED_VAD_ALLOW_PATTERNS = ("VAD/*",)


def download_firered_vad(root: Path, revision: str) -> dict:
    from huggingface_hub import snapshot_download

    target = root / "fireredvad"
    snapshot_download(
        FIRERED_VAD_REPOSITORY,
        revision=revision,
        local_dir=target,
        allow_patterns=list(FIRERED_VAD_ALLOW_PATTERNS),
    )
    return {
        "source": FIRERED_VAD_REPOSITORY,
        "revision": revision,
        "root": "fireredvad",
        "files": hashes(target),
    }


def main() -> None:
    revisions = "\n".join(
        f"  {provider:<10} {revision}" for provider, revision in DEFAULT_REVISIONS.items()
    )
    parser = argparse.ArgumentParser(
        description="Download reviewed, immutable model snapshots.",
        epilog=f"Reviewed default revisions:\n{revisions}",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "provider",
        nargs="?",
        choices=[*MODEL_PROVIDERS, "ser", "tts", "all"],
    )
    parser.add_argument("--models-dir", default="models")
    parser.add_argument(
        "--revision",
        help="Override the reviewed default revision (single repository provider only)",
    )
    parser.add_argument(
        "--list-revisions",
        action="store_true",
        help="Print the reviewed default revisions and exit",
    )
    args = parser.parse_args()

    if args.list_revisions:
        print("Reviewed default model revisions:")
        for provider, revision in DEFAULT_REVISIONS.items():
            print(f"{provider}: {revision}")
        return
    if args.provider is None:
        parser.error("provider is required unless --list-revisions is used")
    if args.revision and args.provider in {"all", "ser", "tts", "diarization"}:
        parser.error("--revision can only override one repository provider at a time")
    if args.revision in {"main", "master"}:
        parser.error("--revision must be an immutable commit/revision, not a moving branch")

    root = Path(args.models_dir)
    selected = (
        list(MODEL_PROVIDERS)
        if args.provider == "all"
        else (
            list(SER_PROVIDERS)
            if args.provider == "ser"
            else (list(TTS_PROVIDERS) if args.provider == "tts" else [args.provider])
        )
    )
    path = root / "model-manifest.json"
    manifest = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    downloaders = {
        "redimnet2": download_redimnet,
        "campplus": download_campplus,
        "ecapa": download_ecapa,
    }
    for provider in selected:
        revision = args.revision or DEFAULT_REVISIONS[provider]
        if is_verified_install(root, provider, revision, manifest):
            print(f"Using verified {provider} at revision {revision}")
            continue
        if provider == "diarization":
            manifest[provider] = download_diarization(root)
            continue
        if provider.startswith("emotion2vec_plus_"):
            print(f"Downloading {provider} at revision {revision}")
            manifest[provider] = download_emotion2vec(root, provider, revision)
            continue
        if provider == "antalia_mini":
            print(f"Downloading {provider} at revision {revision}")
            manifest[provider] = download_antalia_mini(root, revision)
            continue
        if provider == "fireredvad":
            print(f"Downloading {provider} at revision {revision}")
            manifest[provider] = download_firered_vad(root, revision)
            continue
        print(f"Downloading {provider} at revision {revision}")
        manifest[provider] = downloaders[provider](root, revision)
    root.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"Wrote verified file hashes to {path}")


if __name__ == "__main__":
    main()
