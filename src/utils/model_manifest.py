import hashlib
import json
from pathlib import Path

from speaker_recognition.exceptions import ModelUnavailableError


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def verify_model_cache(models_dir: Path, provider: str) -> None:
    """Verify a downloaded provider when a generated model manifest is present."""
    manifest_path = models_dir / "model-manifest.json"
    if not manifest_path.is_file():
        return
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    entry = manifest.get(provider)
    if entry is None:
        raise ModelUnavailableError(
            f"Model manifest has no entry for selected provider '{provider}'"
        )
    root = models_dir / entry["root"]
    for relative, expected in entry.get("files", {}).items():
        path = root / relative
        if not path.is_file():
            raise ModelUnavailableError(f"Model cache file is missing: {path}")
        actual = _sha256(path)
        if actual != expected:
            raise ModelUnavailableError(
                f"Model cache checksum mismatch for {path}: {actual} != {expected}"
            )
