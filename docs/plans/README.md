# Plans

Work that is **designed but not implemented**. Nothing in this folder describes current
behaviour; if any of it disagrees with the code, the code is right and the plan is stale.

| Plan | Scope | State |
|---|---|---|
| [ui-refresh.md](ui-refresh.md) | Layout and copy refresh of the analysis result, analysis form and workspace; no stack or contract change | In progress (R1–R3) |
| [tts.md](tts.md) | Antalia 1 TTS integration: subprocess adapter, UI fragment, tests | Not started |
| [TODO.md](TODO.md) | Open feature and maintenance items, not detailed enough to be plans | Standing list |

Plans record intent and reasoning, not shipped behaviour. When a plan is executed, move what
became true into the matching cluster document and delete or rewrite the plan.

`revizeUI.md` (the rejected React pitch) and `ui-adoption.md` (its adoption plan, delivered
through Phase C) were retired when `ui-refresh.md` was written; the delivered features are
recorded in `docs/interface/ui-standard.md` §8 and the rejected stack in its §4.
