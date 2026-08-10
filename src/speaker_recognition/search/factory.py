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
    if config.search.backend == "numpy":
        backend = NumPySearchBackend(model_key, dimension)
        backend.rebuild(profiles, repository.catalog_revision)
        return backend
    from .faiss_search import FaissSearchBackend

    faiss_backend = FaissSearchBackend(config.paths.index, model_key, dimension)
    try:
        faiss_backend.load()
        metadata_ok = faiss_backend.revision == repository.catalog_revision
        count_ok = faiss_backend._index.ntotal == len(profiles)  # internal validation boundary
        if not metadata_ok or not count_ok:
            raise ValueError("catalog revision or vector count differs")
    except Exception:
        if (
            config.search.on_mismatch == "fail"
            and not rebuild_on_mismatch
            and config.paths.index.exists()
        ):
            raise
        faiss_backend.rebuild(profiles, repository.catalog_revision)
    return faiss_backend
