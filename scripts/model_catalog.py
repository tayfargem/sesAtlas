"""Shared, reviewed model provider catalog for the install and download scripts.

Single source of truth for provider names, named groups and reviewed default
revisions so that ``MODEL_NAMES``, the argparse ``choices`` and the per-provider
revisions cannot drift apart. Standalone stdlib-only: ``install_project.py``
bootstraps the package installation, so nothing here may import
``sa_app`` at module load.
"""

MODEL_PROVIDERS: tuple[str, ...] = (
    "redimnet2",
    "campplus",
    "ecapa",
    "diarization",
    "fireredvad",
    "emotion2vec_plus_base",
    "emotion2vec_plus_large",
    "antalia_mini",
)

SER_PROVIDERS: tuple[str, ...] = ("emotion2vec_plus_base", "emotion2vec_plus_large")

TTS_PROVIDERS: tuple[str, ...] = ("antalia_mini",)

DEFAULT_REVISIONS: dict[str, str] = {
    "redimnet2": "cdc875670034dd7068013ca2ab21ec083a040ff8",
    "campplus": "a045b2afcaa9c3049c98a9215a2bc274407ab237",
    "ecapa": "0f99f2d0ebe89ac095bcc5903c4dd8f72b367286",
    "diarization": "official-release-assets",
    "fireredvad": "7990aaccc6b7aec1e527743bd30201f2c4a03b8c",
    "emotion2vec_plus_base": "ff826f296ee8d43eccf03f955defdde668c21648",
    "emotion2vec_plus_large": "6b7a78bba3268a48d87d3d8ebb99f68a93c41d6b",
    "antalia_mini": "8a79528770af2ed5cb6d3b9ac1248d370429f272",
}
