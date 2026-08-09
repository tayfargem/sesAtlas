import hashlib
import json

import pytest

from speaker_recognition.exceptions import ModelUnavailableError
from speaker_recognition.utils.model_manifest import verify_model_cache


def test_model_manifest_detects_tampering(tmp_path):
    provider = tmp_path / "provider"
    provider.mkdir()
    model = provider / "model.bin"
    model.write_bytes(b"expected")
    manifest = {
        "test": {
            "root": "provider",
            "files": {"model.bin": hashlib.sha256(b"expected").hexdigest()},
        }
    }
    (tmp_path / "model-manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    verify_model_cache(tmp_path, "test")
    model.write_bytes(b"tampered")
    with pytest.raises(ModelUnavailableError, match="checksum mismatch"):
        verify_model_cache(tmp_path, "test")
