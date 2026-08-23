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
    rebuild_on_mismatch: bool = False,
) -> SpeakerSearchBackend:
    profiles = repository.list_profiles(model_key)
    references = repository.list_references(model_key)
    if config.search.backend == "numpy":
        backend = NumPySearchBackend(model_key, dimension, config.search)
        backend.rebuild(profiles, repository.catalog_revision, references or None)
        return backend
    from .faiss_search import FaissSearchBackend

    faiss_backend = FaissSearchBackend(config.paths.index, model_key, dimension, config.search)
    try:
        faiss_backend.load()
        metadata_ok = faiss_backend.revision == repository.catalog_revision
        expected_references = len(references) if references else len(profiles)
        count_ok = (
            faiss_backend._index.ntotal == expected_references
            and faiss_backend._centroid_index.ntotal == len(profiles)
        )
        if not metadata_ok or not count_ok:
            raise ValueError("catalog revision or vector count differs")
        faiss_backend._set_catalog(
            profiles,
            references or faiss_backend._synthetic_references(profiles),
        )
    except Exception as exc:
        format_upgrade = (
            "hybrid index files are missing" in str(exc) or "scoring_version" in str(exc)
        )
        if (
            config.search.on_mismatch == "fail"
            and not rebuild_on_mismatch
            and config.paths.index.exists()
            and not format_upgrade
        ):
            raise
        faiss_backend.rebuild(profiles, repository.catalog_revision, references or None)
    return faiss_backend
