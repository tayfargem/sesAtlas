# Operations

Running, measuring and maintaining the system, plus the honest record of what is currently
unfinished.

| Document | Covers |
|---|---|
| [benchmark-and-datasets.md](benchmark-and-datasets.md) | Benchmark harness, calibration, dataset preparation, how results are reported |
| [artifacts.md](artifacts.md) | Inventory of model snapshots and datasets that are not downloaded, and the policy for keeping large files out of Git |
| [known-limitations.md](known-limitations.md) | Open technical debt and current limits, each with its context and the reason it matters |
| [lessons-learned.md](lessons-learned.md) | Engineering conclusions worth not rediscovering: service lifecycle, catalog resilience, stereo semantics, inference isolation, cache thread safety |

[known-limitations.md](known-limitations.md) is the place to record newly discovered debt.
[lessons-learned.md](lessons-learned.md) is for conclusions that are *not* bugs — rules that
should shape the next design. Do not mix the two.

The live task list is `todo.list` at the repository root, not a document in this cluster.
