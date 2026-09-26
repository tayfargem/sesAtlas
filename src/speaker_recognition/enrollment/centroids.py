"""Compatibility shim: this module now lives in :mod:`sa_speaker.enrollment.centroids`."""

from sa_speaker.enrollment.centroids import (
    aggregate_embeddings,
    generate_sub_centers,
    normalize_l2,
    normalize_l2_batch,
)

__all__ = [
    "aggregate_embeddings",
    "generate_sub_centers",
    "normalize_l2",
    "normalize_l2_batch",
]
