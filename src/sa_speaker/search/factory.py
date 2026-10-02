from sa_core.exceptions import SearchIndexMismatchError
from sa_speaker.config import SpeakerSettings
from sa_speaker.persistence import SpeakerRepository

from .base import SpeakerSearchBackend
from .numpy_search import NumPySearchBackend


def create_search_backend(
    config: SpeakerSettings,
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
        counts = faiss_backend.index_counts()
        expected_references = len(references) if references else len(profiles)
        metadata_ok = counts["revision"] == repository.catalog_revision
        count_ok = (
            counts["reference_count"] == expected_references
            and counts["centroid_count"] == len(profiles) + counts["sub_center_count"]
        )
        if not metadata_ok or not count_ok:
            raise SearchIndexMismatchError(
                "catalog revision or vector count differs between database "
                f"(revision {repository.catalog_revision}, {len(profiles)} profiles, "
                f"{len(references)} references) and index files "
                f"(revision {counts['revision']}, {counts['reference_count']} vectors, "
                f"{counts['centroid_count']} centroids)",
                reason=SearchIndexMismatchError.CATALOG_DIVERGENCE,
            )
        faiss_backend.set_catalog(profiles, references or None)
    except SearchIndexMismatchError as exc:
        # A format or profile-mode change is lossless to rebuild. Divergence from
        # the catalog is not: on_mismatch=rebuild means the index follows the
        # database, on_mismatch=fail means the operator is told rather than have
        # their index silently overwritten. A model or metric change is lossless
        # too, but it only rebuilds through the explicit rebuild_on_mismatch
        # path (configuration apply) so a stale index can never be swapped out
        # from under an operator who asked to be told.
        rebuildable = exc.reason in {
            SearchIndexMismatchError.MISSING_FILES,
            SearchIndexMismatchError.METADATA,
            SearchIndexMismatchError.PROFILE_MODE,
        }
        stale_over_empty = (
            exc.reason == SearchIndexMismatchError.CATALOG_DIVERGENCE and catalog_empty
        )
        if (
            config.search.on_mismatch == "fail"
            and not rebuild_on_mismatch
            and config.paths.index.exists()
            and not rebuildable
            and not stale_over_empty
        ):
            if exc.reason == SearchIndexMismatchError.CATALOG_DIVERGENCE:
                raise ValueError(
                    f"{exc}. Set search.on_mismatch=rebuild in Ayarlar to rebuild "
                    "automatically, or archive data/indexes/speakers.faiss* files."
                ) from exc
            raise
        faiss_backend.rebuild(profiles, repository.catalog_revision, references or None)
    except Exception:
        # Not a typed divergence: a corrupt sidecar, an unreadable index or a
        # truncated file. Rebuilding is the only recovery, which is what this did
        # before the reasons were typed, so it keeps doing so. ``fail`` mode still
        # surfaces the failure rather than silently replacing the operator's index.
        if (
            config.search.on_mismatch == "fail"
            and not rebuild_on_mismatch
            and config.paths.index.exists()
        ):
            raise
        faiss_backend.rebuild(profiles, repository.catalog_revision, references or None)
    return faiss_backend
