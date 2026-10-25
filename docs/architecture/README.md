# Architecture

How the system is put together: layers, the processing pipeline, how services are constructed, and how configuration profiles work.

| Document | Covers |
|---|---|
| [architecture.md](architecture.md) | Design goal, layers, layout decisions, service construction, subprocess inference isolation, thread budget, the `process` flow, deliberate scope limits, extension points |
| [configuration.md](configuration.md) | Shipped YAML profiles, override syntax (`--set` and dotted sugar), call-center profile, one-line launch equivalents, Makefile targets, enrollment profiling, migration notes |
| [default-parameters-and-models.md](default-parameters-and-models.md) | Complete reference of all default parameters across configuration sections and inventory of ML models |

Configuration keys, paths and defaults are the contract with operators. When you change one, update [configuration.md](configuration.md) and the shipped files under `config/` together.

Boundary rules between these layers and the engines are in [../interface/ui-standard.md](../interface/ui-standard.md) §3.
