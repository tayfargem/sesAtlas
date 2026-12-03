# Recovering from a FAISS index mismatch

Status verified: 0.130.3 working tree (2026-12-03)

## Symptom

When settings are saved or applied, an error of the following kind may appear:

```text
catalog revision or vector count differs between database
(revision 25, 25 profiles, 276 references) and index files
(revision 1, 4 vectors, 1 centroids)
```

This does not mean the speaker data is corrupted. The SQLite database (`paths.database`) is the **source of truth** for speaker profiles and references. The search index is four regenerable files per
model — `speakers.faiss` (reference float index), `speakers.faiss.centroids` (profile centroid index), `speakers.faiss.binary` (reference binary codes), `speakers.faiss.centroids.binary` (centroid
binary codes) — plus the `speakers.faiss.json` metadata sidecar (field list in [similarity-and-search.md](similarity-and-search.md#faiss-backend)).

In the example the SQLite catalog revision is 25 while the on-disk index revision is 1; there are also 25 profiles and 276 references against only 4 reference vectors and 1 centroid. These values
indicate the index files are stale or incomplete.

## Safe fix

1. In Ayarlar / Settings find `search.on_mismatch` (the settings filter can narrow to that key) and set it to `rebuild`.
2. Save and apply the settings. A filtered submit now changes only the keys on that filtered page; the application rebuilds the FAISS index from the
   active SQLite profiles that fit the selected embedding model.
3. Afterwards you may set the option back to `fail`. The `fail` default is kept because it
   makes unexpected catalog/index differences visible.

Alternatively, while the service is stopped, **archive** the `data/indexes/speakers.faiss*` files into another folder instead of deleting them, and restart the service. A missing index is rebuilt with
the selected rebuild policy when the SQLite catalog is not empty.

## Why does the previous service keep running?

Applying/saving settings first builds the new service tree completely. If the new search index cannot be created, this temporary tree is discarded and the running service is not replaced atomically.
So the on-screen "Previous service keeps running" message means a failed setting change did not interrupt the live search service.

When `search.on_mismatch=rebuild` is explicitly selected, or the embedding/profile approach changes, the index is regenerated from the database. Rebuilding only the FAISS files cannot restore lost
SQLite profiles; make sure the database is reachable first.
