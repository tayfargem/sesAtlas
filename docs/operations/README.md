# Operations

Running, measuring and maintaining the system, plus the honest record of what is currently
unfinished.

| Document | Covers |
|---|---|
| [benchmark-and-datasets.md](benchmark-and-datasets.md) | Benchmark harness, calibration, dataset preparation, how results are reported |
| [COVERAGE.md](COVERAGE.md) | Test coverage snapshot: line coverage per package and per file, worst first (`COVERAGE.html` is the styled view of the same data). Regenerate with `make coverage`; the Coverage workflow reruns it on commits that change the tests or the source under test |
| [artifacts.md](artifacts.md) | Inventory of model snapshots and datasets that are not downloaded, and the policy for keeping large files out of Git |
| [backup-and-restore.md](backup-and-restore.md) | What to back up, consistent backup/restore procedures, corruption detection and the storage troubleshooting table |
| [known-limitations.md](known-limitations.md) | Open technical debt and current limits, each with its context and the reason it matters |
| [lessons-learned.md](lessons-learned.md) | Engineering conclusions worth not rediscovering: service lifecycle, catalog resilience, stereo semantics, inference isolation, cache thread safety |
| [bug-scan-2026-10-08.md](bug-scan-2026-10-08.md) | Full backend/frontend bug scan of 0.95.2: findings, evidence and the fix order; fixed items are marked in `ISSUES.md` Session 2 |

[known-limitations.md](known-limitations.md) is the place to record newly discovered debt.
[lessons-learned.md](lessons-learned.md) is for conclusions that are *not* bugs — rules that
should shape the next design. Do not mix the two.

The live task list is `docs/plans/TODO.md`, not a document in this cluster.
