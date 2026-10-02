# Plan: split `sa_app/api/app.py` into routers

Status: in progress (commit 1 of the shared runtime plumbing landed)
Tracked as *Phase 5b* in [TODO.md](TODO.md)

`create_app` registers every REST route as a closure over the local `state` object. It works
and is fully covered by the test suite, but it is the last structural item the engine split
left behind: the package move landed in `0.63.5` and the router split did not. As of `0.82.0`
the file is 2,373 lines holding 66 routes, and `api/routers/` still contains only `ui.py`.

## Target layout

Modules under `sa_app/api/routers/`, mirroring what `routers/ui.py` already does: a
module-level `APIRouter` that reads runtime state from `request.app.state` instead of
closing over `state`.

| Router | Routes |
|---|---|
| `speakers.py` | list, config status, coherence, bulk, merge, duplicates, auto-merge, rename, tag, restore, references, delete reference |
| `enrollment.py` | enroll, enroll batch, enroll record/persona, GSM enroll, data-source enroll |
| `analysis.py` | process, identify, verify, embed, emotion, job control, batch analysis |
| `system.py` | health, ready, version, configuration get/validate/apply/save, embedding models, benchmarks |
| `stt.py` | transcription endpoints and artifacts |
| `sources.py` | data sources, inventory, files, library recordings, path browse/select |
| `playback.py` | upload/retain and serve-by-token |
| `ui.py` | already split — leave alone |

## Rules

- one router per commit, so each is reviewable and revertable on its own;
- no route, request model, response key or status code may change; the contract is frozen;
- `create_app` keeps the middlewares, lifespan, `ServiceState` and the `include_router` calls;
- run `make quality` plus `tests/integration/test_api.py` and
  `tests/integration/test_ui_smoke.py` per router, since those exercise the real route table.

## Note on the operator surface

`ui.py` is already a router and is explicitly out of scope here, but it has grown alongside
the JSON surface: the catalog duplicate-report merges added four POST routes
(`merge-selected`, `auto-merge`, the reference-audio stream and the inventory partial) on top
of the speaker CRUD forms. Splitting the *JSON* app will not shrink `ui.py`, so if the goal is
a smaller file rather than a cleaner route table, say so before starting.
