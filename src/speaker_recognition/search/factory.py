from speaker_recognition.config.models import ApplicationConfig
from speaker_recognition.persistence import SpeakerRepository

from .base import SpeakerSearchBackend
from .numpy_search import NumPySearchBackend


def create_search_backend(
    config: ApplicationConfig,
    repository: SpeakerRepository,
    model_key: str,
    dimension: int,
    *,
    profile_mode: str = "multi_reference",
    rebuild_on_mismatch: bool = False,
) -> SpeakerSearchBackend:
    profiles = repository.list_profiles(model_key)
    references = repository.list_references(model_key)
    if config.search.backend == "numpy":
        backend = NumPySearchBackend(model_key, dimension, config.search)
        backend.rebuild(profiles, repository.catalog_revision, references or None)
        return backend
    from .faiss_search import FaissSearchBackend

    faiss_backend = FaissSearchBackend(
        config.paths.index, model_key, dimension, config.search, profile_mode=profile_mode
    )
    # The database is the source of truth. When its catalog is completely empty,
    # any on-disk index is stale from an earlier catalog and rebuilding it is
    # lossless, so the fail-fast guard must not apply.
    catalog_empty = not profiles and not references
    try:
        faiss_backend.load()
        metadata_ok = faiss_backend.revision == repository.catalog_revision
        expected_references = len(references) if references else len(profiles)
        count_ok = (
            faiss_backend._index.ntotal == expected_references
            and faiss_backend._centroid_index.ntotal
            == len(profiles) + len(faiss_backend._sub_center_by_id)
        )
        if not metadata_ok or not count_ok:
            raise ValueError(
                "catalog revision or vector count differs between database "
                f"(revision {repository.catalog_revision}, {len(profiles)} profiles, "
                f"{len(references)} references) and index files "
                f"(revision {faiss_backend.revision}, {faiss_backend._index.ntotal} vectors, "
                f"{faiss_backend._centroid_index.ntotal} centroids)"
            )
        faiss_backend._set_catalog(
            profiles,
            references or faiss_backend._synthetic_references(profiles),
        )
    except Exception as exc:
        format_upgrade = (
            "hybrid index files are missing" in str(exc)
            or "scoring_version" in str(exc)
            or "profile mode differs" in str(exc)
        )
        stale_over_empty = (
            catalog_empty and "catalog revision or vector count differs" in str(exc)
        )
        if (
            config.search.on_mismatch == "fail"
            and not rebuild_on_mismatch
            and config.paths.index.exists()
            and not format_upgrade
            and not stale_over_empty
        ):
            if str(exc).startswith("catalog revision or vector count differs"):
                raise ValueError(
                    f"{exc}. Set search.on_mismatch=rebuild in Ayarlar to rebuild "
                    "automatically, or archive data/indexes/speakers.faiss* files."
                ) from exc
            raise
        faiss_backend.rebuild(profiles, repository.catalog_revision, references or None)
    return faiss_backend
