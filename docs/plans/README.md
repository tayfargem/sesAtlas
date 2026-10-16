# Plans

[TODO.md](TODO.md) is the live task list and the only authoritative one: one checkbox per open
item, and a completed item is removed from it in the commit that finishes the work.

The other files here are **designed but not implemented** (and [issues.md](issues.md) records
documentation claims the repository does not yet satisfy — distinct from the repository-root
[`ISSUES.md`](../../ISSUES.md), which tracks session-audit issues). Nothing in this folder
describes
current behaviour; if any of it disagrees with the code, the code is right and the plan is
stale. An item graduates from `TODO.md` into a plan file here once it needs more than a line of
reasoning.

| Plan | Scope | State |
|---|---|---|
| [multi-job-scheduling.md](multi-job-scheduling.md) | Concurrent long + one-shot jobs, warm-worker pool, catalog-mutation gating | Delivered in 0.102.0; kept as the decision record |
| [issues.md](issues.md) | Documentation claims that the repository does not satisfy; each needs an owner decision | Open |
| [plan.md](plan.md) | Frontend cleanup plan — dead CSS, inert `hx-confirm`, playback errors, eyebrows, design tokens | Delivered in 0.99.1–0.99.4; residual: inert `hx-confirm` kept as the test-suite confirmation marker |
| [two-speaker-diarization-matching-speed.md](two-speaker-diarization-matching-speed.md) | Second-speaker recall, score consistency, speed for call-center recordings | Phases 0–3 + C2/C3/C5 delivered (0.98.0–0.99.0); ablations and C4/C6 open, tracked in TODO.md |
| [SESSION_AUDITS_CLEANUP.md](SESSION_AUDITS_CLEANUP.md) | 2026-10-16 re-verification of every Session 1–3 audit finding against 0.103.2 | All findings fixed/documented; verification record |
| [refinement-gui-dedup.md](refinement-gui-dedup.md) | Redundancy, duplication and stale-code cleanup across the UI, router, i18n and engine packages (2026-10-16 audit) | Phases 0/1/5.1 delivered 0.106.3–0.106.5; Phases 2–5 open |
| [session-1-verification.md](session-1-verification.md) | Session 1 report — parallel execution & test coverage | Historical record; superseded by [`ISSUES.md`](../../ISSUES.md) |
| [session-2-bug-security-scan.md](session-2-bug-security-scan.md) | Session 2 report — repository-wide bug & security scan | Historical record; superseded by [`ISSUES.md`](../../ISSUES.md) |
| [session-3-optimization.md](session-3-optimization.md) | Session 3 report — optimization & pipeline design | Historical record; superseded by [`OPTIMIZATIONS.md`](../../OPTIMIZATIONS.md) |

Plans record intent and reasoning, not shipped behaviour. When a plan is executed, move what
became true into the matching cluster document and delete the plan. `revizeUI.md` (the rejected
React pitch), `ui-adoption.md` (its adoption plan, delivered through Phase C) and
`ui-refresh.md` (delivered in `0.64.0`–`0.66.0`) were retired this way; the delivered features
are recorded in `docs/interface/ui-standard.md` §8 and `docs/interface/api-and-ui.md`.
