# Plans

Work that is **designed but not implemented**. Nothing in this folder describes current
behaviour; if any of it disagrees with the code, the code is right and the plan is stale.

| Plan | Scope | State |
|---|---|---|
| [tts.md](tts.md) | Antalia 1 TTS integration: subprocess adapter, UI fragment, tests | Not started |
| [api-router-split.md](api-router-split.md) | Split the remaining 66 REST routes out of `api/app.py` (Phase 5b) | Not started |
| [TODO.md](TODO.md) | Open feature and maintenance items, not detailed enough to be plans | Standing list |

Plans record intent and reasoning, not shipped behaviour. When a plan is executed, move what
became true into the matching cluster document and delete or rewrite the plan.

`revizeUI.md` (the rejected React pitch) and `ui-adoption.md` (its adoption plan, delivered
through Phase C) were retired when the UI refresh was planned, and `ui-refresh.md` (the
refresh itself: aligned analysis timelines, described operation cards, no fake-state
checklist) was retired when its three steps landed in `0.64.0`–`0.66.0`. The delivered
features are recorded in `docs/interface/ui-standard.md` §8 and `docs/interface/api-and-ui.md`.
