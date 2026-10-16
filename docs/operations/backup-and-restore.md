# Backup, restore and recovery

Status verified: 0.105.0 working tree (2026-10-16)

The system holds a biometric catalog: speaker identities, embedding profiles and reference
metadata (each reference records the source file and speech ranges it was built from) under
`data/`. This runbook covers what to back up, how to take a consistent backup,
how to restore it, and the symptom→cause→action table for storage failures.

The SQLite catalog (`paths.database`) is the **source of truth**. The FAISS search index
is regenerable from it; every other artifact is either an operational record or
recreatable. Back up around the database, not the index.

## What to back up

| Path | Content | Lost without a backup? |
|---|---|---|
| `data/database/speakers.db` | The catalog: speakers, profiles, references, sample metadata, sub-centers, run history | Yes — the authoritative copy |
| `data/enrollment/` | Legacy retained reference audio (copied by versions before 0.105.0; nothing writes here anymore) | No — the catalog still matches and references play from their original source files |
| `data/data-sources.db` | Registered data sources | Yes — must be re-registered manually |
| `data/calibration/matching.json` | Calibrated thresholds | No — recalibratable, but the calibration run must be repeated |
| `data/audit/decisions.jsonl` | Identity-decision audit trail (`api.decision_audit`) | Yes — a compliance record |
| `data/database/jobs.db` | Job history | Operational record only |
| `data/transcripts/` | STT artifacts (bounded by `stt.retention_days`) | Operational record only |
| `config/*.yaml`, `.gui-local.json` | Configuration profiles and applied settings | Keep with the deployment |
| `models/` | Embedding/STT weights | No — re-downloadable (`scripts/download_models.py`), but large; exclude from small backups |
| `data/indexes/speakers.faiss*` | Search index and metadata sidecar | No — rebuilt from the catalog |
| `data/database/api-instance.json` | Single-instance lease | Never back up or restore — transient |

## Backup procedure

The only fully consistent backup is taken while the instance is stopped: the lease guard
guarantees a single writer, and a stopped writer means no in-flight WAL frames.

1. Stop the instance (container or process).
2. Copy the paths marked "Yes" above, plus whichever operational records your retention
   policy requires.
3. Verify the database copy: `sqlite3 data/database/speakers.db "PRAGMA integrity_check;"`
   must print `ok`.
4. Restart and confirm `/ready` returns 200.

When stopping is not possible, take a hot snapshot with SQLite's backup API instead of
copying the file — it produces a consistent image without the `-wal`/`-shm` sidecars:

```bash
sqlite3 data/database/speakers.db ".backup '/backup/speakers.db'"
```

## Restore procedure

1. Stop the instance.
2. Restore `data/database/speakers.db` and the other artifacts from the backup.
3. Handle the search index: a restored (older) catalog with a newer on-disk index fails
   the startup revision check by design. Either archive the `data/indexes/speakers.faiss*`
   files away (a missing index is rebuilt from the catalog on startup) or, with the
   service still stopped, rebuild explicitly:
   ```bash
   .venv/bin/python scripts/rebuild_index.py --config config/base.yaml
   ```
4. If startup reports the instance lease is held, the message names the owning pid; when
   that process is gone, remove `data/database/api-instance.json`.
5. Start the instance, confirm `/ready`, check the catalog size via `GET /v1/speakers`,
   and read a few records back via `GET /v1/audit/decisions`.

## Corruption detection

A damaged `speakers.db` fails at startup as `DatabaseCorruptionError`: the message names
the database path, a best-effort `PRAGMA integrity_check` verdict and the restore steps
above. Locks, permissions and busy timeouts are runtime conditions, not corruption, and
keep their own errors.

## Troubleshooting

| Symptom | Cause | Action |
|---|---|---|
| `DatabaseCorruptionError` at startup | Damaged `speakers.db` | Restore from a backup (this runbook) |
| `catalog revision or vector count differs between database … and index files` | Index/catalog divergence, e.g. after a restore | [../engines/faiss-index-recovery.md](../engines/faiss-index-recovery.md) |
| `Matching calibration fingerprint does not match the active scoring configuration` | The scoring config drifted from the calibration artifact | Recalibrate (`scripts/calibrate_threshold.py`) or restore `matching.json`; see [../engines/similarity-and-search.md](../engines/similarity-and-search.md) |
| Startup refuses: another instance holds the lease | A live second process, or a stale lease from a crashed one | The refusal names the pid; if it is dead, remove `data/database/api-instance.json` |
| `sqlite3.OperationalError: database is locked` | An outside writer (e.g. a manual `sqlite3` session) | Close it — the application is the only intended writer |
| `ModelUnavailableError` at startup | Missing model weights | `.venv/bin/python scripts/download_models.py` |
| Restored backup contains `-wal`/`-shm` files | The file was copied while running | Prefer the stopped-instance or `.backup` procedure; the sidecars of a different database can confuse recovery |
