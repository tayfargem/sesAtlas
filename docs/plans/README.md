# Plans

[TODO.md](TODO.md) is the live task list and the only authoritative one: one checkbox per open
item, and a completed item is removed from it in the commit that finishes the work.

The other files here are **designed but not implemented**. Nothing in this folder describes
current behaviour; if any of it disagrees with the code, the code is right and the plan is
stale. An item graduates from `TODO.md` into a plan file here once it needs more than a line of
reasoning.

| Plan | Scope | State |
|---|---|---|
| [tts.md](tts.md) | Antalia 1 TTS integration: subprocess adapter, UI fragment, tests | Not started |
| [api-router-split.md](api-router-split.md) | Split the remaining 66 REST routes out of `api/app.py` (Phase 5b) | Not started |
| [audit-remediation.md](audit-remediation.md) | Staged remediation of the 2026-10-02 full-tree audit | In progress |
| [audit-remediation.md](audit-remediation.md) | Execute the 2026-10-02 project audit findings in four stages | In progress |

Plans record intent and reasoning, not shipped behaviour. When a plan is executed, move what
became true into the matching cluster document and delete the plan. `revizeUI.md` (the rejected
React pitch), `ui-adoption.md` (its adoption plan, delivered through Phase C) and
`ui-refresh.md` (delivered in `0.64.0`–`0.66.0`) were retired this way; the delivered features
are recorded in `docs/interface/ui-standard.md` §8 and `docs/interface/api-and-ui.md`.
