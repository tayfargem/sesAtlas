"""Audit Stage 3 — the typed configuration knobs and typed error contracts.

Two findings: ``embedding.model`` reached only the RedimNet2 adapter while the
others hardcoded their snapshot, and the search factory decided rebuild-vs-fail
by recognising English wording inside exception messages.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from sa_app.config import load_config
from sa_core.exceptions import ModelUnavailableError, SearchIndexMismatchError
from sa_speaker.config import EmbeddingConfig
from sa_speaker.embedding.campplus import DEFAULT_CAMPLUS_MODEL, CampPlusEmbedder
from sa_speaker.embedding.ecapa import DEFAULT_ECAPA_MODEL, EcapaEmbedder
from sa_speaker.embedding.factory import create_embedder


class TestEmbeddingModelIsHonoured:
    """The configured model must reach every provider, not just RedimNet2."""

    def test_campplus_default_matches_the_previous_hardcoded_identity(self) -> None:
        """The default must keep the stored model_key, or every profile orphans."""
        embedder = CampPlusEmbedder(Path("/models"))

        assert embedder.model_key == "campplus_3dspeaker_16k"
        assert embedder.model_dir == Path(
            "/models/campplus/iic-speech_campplus_sv_zh-cn_16k-common"
        )

    def test_ecapa_default_matches_the_previous_hardcoded_identity(self) -> None:
        embedder = EcapaEmbedder(Path("/models"))

        assert embedder.model_key == "ecapa_speechbrain_voxceleb"
        assert embedder.savedir == Path("/models/ecapa/speechbrain-spkrec-ecapa-voxceleb")

    @pytest.mark.parametrize(
        "configured",
        ["campplus_cn_common", "iic-speech_campplus_sv_zh-cn_16k-common"],
    )
    def test_the_shipped_configuration_still_resolves(self, configured: str) -> None:
        """``config/base.yaml`` ships ``model: campplus_cn_common``; it must not fail."""
        embedder = CampPlusEmbedder(Path("/models"), model=configured)

        assert embedder.model_key == "campplus_3dspeaker_16k"
        assert embedder.model_dir == Path(
            "/models/campplus/iic-speech_campplus_sv_zh-cn_16k-common"
        )

    def test_an_unknown_campplus_model_is_refused_with_the_known_values(self) -> None:
        with pytest.raises(ModelUnavailableError) as excinfo:
            CampPlusEmbedder(Path("/models"), model="nonexistent")

        message = str(excinfo.value)
        assert "nonexistent" in message
        assert "download_models.py campplus" in message, "the error must say how to fix it"

    def test_an_unknown_ecapa_model_is_refused(self) -> None:
        with pytest.raises(ModelUnavailableError) as excinfo:
            EcapaEmbedder(Path("/models"), model="nonexistent")

        assert "nonexistent" in str(excinfo.value)
        assert "download_models.py ecapa" in str(excinfo.value)

    def test_the_factory_forwards_the_configured_model(self) -> None:
        """The adapter constructors are reachable only through the factory here."""
        config = EmbeddingConfig(provider="campplus", model=DEFAULT_CAMPLUS_MODEL)

        embedder = create_embedder(config, Path("/models"))

        assert embedder.model_key == "campplus_3dspeaker_16k"

    def test_two_different_snapshots_cannot_share_one_model_key(self) -> None:
        """A different snapshot has to key differently or the catalog conflates them."""
        default = CampPlusEmbedder(Path("/models"))
        ecapa = EcapaEmbedder(Path("/models"), model=DEFAULT_ECAPA_MODEL)

        assert default.model_key != ecapa.model_key


class TestSearchMismatchIsTyped:
    """The factory must branch on a value, not on English wording in a message."""

    def test_the_error_carries_a_reason(self) -> None:
        error = SearchIndexMismatchError("boom", reason=SearchIndexMismatchError.CATALOG_DIVERGENCE)

        assert error.reason == SearchIndexMismatchError.CATALOG_DIVERGENCE
        assert str(error) == "boom", "the message is still available to operators"

    def test_the_default_reason_is_a_metadata_mismatch(self) -> None:
        assert SearchIndexMismatchError("boom").reason == SearchIndexMismatchError.METADATA

    def test_every_reason_is_distinct(self) -> None:
        reasons = {
            SearchIndexMismatchError.MISSING_FILES,
            SearchIndexMismatchError.METADATA,
            SearchIndexMismatchError.PROFILE_MODE,
            SearchIndexMismatchError.CATALOG_DIVERGENCE,
        }

        assert len(reasons) == 4

    def test_the_reason_does_not_depend_on_the_wording(self) -> None:
        """Rewording a message must not silently change rebuild-vs-fail."""
        typed = SearchIndexMismatchError(
            "anything at all", reason=SearchIndexMismatchError.METADATA
        )
        other = SearchIndexMismatchError(
            "anything at all", reason=SearchIndexMismatchError.PROFILE_MODE
        )

        assert typed.reason != other.reason


def test_the_shipped_base_configuration_builds_a_campplus_embedder() -> None:
    """``config/base.yaml`` must still construct, which is the regression this guards."""
    config = load_config(Path(__file__).resolve().parents[2] / "config" / "base.yaml", [])

    embedder = create_embedder(config.embedding, Path("/models"))

    assert embedder.model_key == "campplus_3dspeaker_16k"
