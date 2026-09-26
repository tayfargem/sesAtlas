# Plans

Work that is **designed but not implemented**. Nothing in this folder describes current
behaviour; if any of it disagrees with the code, the code is right and the plan is stale.

| Plan | Scope | State |
|---|---|---|
| [engine-split.md](engine-split.md) | Splitting `src/speaker_recognition` into independent engine packages (`sa_core`, `sa_speaker`, `sa_stt`, `sa_tts`, `sa_emotion`) with `sa_app` as the only control layer | Implemented except the final `api/app.py` router split: `sa_core`, `sa_stt`, `sa_emotion`, `sa_speaker` (with its `SpeakerEngine` facade), the whole host layer in `sa_app` including `config/assembly.py`, the reserved `sa_tts` slot, and the compatibility package deleted; every package is covered by the boundary and import-isolation tests |
| [ui-adoption.md](ui-adoption.md) | Browser UI result visualisation, job progress and shell work adopted from the source feature document; Phase D is gated on owner decisions | Phases 0/A/B/C delivered; Phase D unstarted |
| [tts.md](tts.md) | Antalia 1 TTS integration: subprocess adapter, UI fragment, tests | Not started |

Plans record intent and reasoning, not shipped behaviour. When a plan is executed, move what
became true into the matching cluster document and delete or rewrite the plan.
