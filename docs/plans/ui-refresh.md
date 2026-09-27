# Plan — UI refresh: simple and functional

Target repo: `/home/tyf/spid/sesAtlas`
Baseline: `0.63.7`, working tree clean.
Status: **in progress.**

**What this plan is.** A refresh of the three surfaces operators actually touch — the
analysis result, the analysis form and the workspace — with layout and copy only. It adds
no library, no build step, no backend contract and no client state. `docs/interface/ui-standard.md`
remains the governing standard; every step obeys its hard rules.

**What this plan replaces.** `revizeUI.md` (the rejected React pitch) and `ui-adoption.md`
(its adoption plan, whose Phases 0/A/B/C are delivered) are deleted with this plan's first
commit. The adopted features remain in the tree and in `ui-standard.md` §8; the rejected
stack remains recorded in `ui-standard.md` §4. The one layout idea from `revizeUI.md` §2B
that was adopted in content but never in layout — the multi-pane analysis screen — is
picked up here as step R1, on the existing stack.

**The audience constraint still rules:** 5–10 operators per install. Every change below
makes the operator's one-screen glance better; none of them adds a capability.

---

## R1 — Analysis result: one aligned view instead of a long stack

**Delivered in `0.64.0`.**

The result card currently stacks media, gauge, chart, match table, emotion block and
transcript in one column, so the player and the transcript are several screens apart and
the two time-aligned strips (speaker timeline, sentiment) sit in different sections.

- **R1a Align the two timelines.** Move the sentiment strip out of the emotion section and
  into the media block, directly under the speaker timeline, so waveform, speakers and
  sentiment share one scale and one glance. The timestamped window list stays in the
  emotion section as the accessible fallback. No JavaScript change: the painter already
  looks the strip up inside `[data-result]`.
- **R1b Two result columns on wide screens.** Wrap the result blocks in a grid that places
  the outcome column (gauge, chart, match table, emotion) beside the transcript column on
  wide viewports and collapses to today's single column below ~1000px. DOM order stays
  outcome-then-transcript so keyboard focus and reading order match the visual order —
  this deliberately deviates from `revizeUI.md`'s transcript-left sketch, which would have
  put focus order and visual order in conflict.
- **R1c Bound the transcript column.** Give the transcript list a max-height with
  overflow, like the emotion list already has, so the two-column view keeps the whole
  result on roughly one screen.

No payload key, route or partial contract changes. The raw JSON `<details>` and the CSV
link stay full-width below the grid.

**Checks:** unit — the partial still renders with a completed job fixture, both strips
inside the media block; Playwright — `.speaker-timeline` and `.sentiment-strip` still
paint, transcript seek still moves the audio.

## R2 — Analysis form: operation picker with descriptions

**Delivered in `0.65.0`.**

Replace the operation `<select>` with a native radio group styled as cards: one card per
operation, each carrying its label and a one-line description of what it produces
(`identify` → ranked matches against the catalog; `verify` → one speaker, one decision;
`process` → diarized segments; `emotion` → per-window sentiment; `transcribe` → text).
Radios submit the same form field the select did, so the POST contract, the deep links
(`?operation=`) and the source picker's hidden carry-through field are untouched.
`_ANALYSIS_OPERATIONS` grows a help key per operation so the i18n completeness test can
see keys a literal template scan cannot.

**Checks:** unit — every operation has a label *and* help key in both locales; a deep link
checks the matching radio; the POST still starts the chosen operation.

## R3 — Workspace: remove the fake-state checklist

The workspace's "first check" card renders a static ✓ for sources and → for enrolment and
analysis regardless of the real state, duplicating the workflow steps above it with marks
that never change. Delete the card, its orphaned i18n keys and its orphaned CSS. The hero
already shows the real readiness figures and the recent-result card already links the
operator back into their work; the grid tightens to the current-source card and the
recent-result card.

**Checks:** unit — the page renders without the checklist card and no template or catalog
key is orphaned; existing shell/i18n suites pass.

---

## Non-goals

No Phase D item (TTS, Netgsm ingestion, file-vs-file comparison, browser auth) — those are
backend-first and decision-gated, tracked in [TODO.md](TODO.md) and [tts.md](tts.md). No
live-STT screen (forbidden by `ui-standard.md` §5: `/v1/stream` needs two channels a
browser mic cannot provide). No visual redesign of the shell — the left panel, header and
theme toggle shipped in `0.63.0`/`0.51.0` and stay as they are.

## Verification matrix

| Step | Primary check |
|---|---|
| R1 | Playwright: both strips paint in the media block; transcript click still seeks; unit: partial renders with two columns present |
| R2 | Unit: radio group submits; deep link preselects; help keys complete in both locales |
| R3 | Unit: no checklist card; no orphaned keys; shell tests green |

Every step additionally runs `pytest tests/unit`, `ruff check .`, `mypy`, and the
Playwright suite `tests/integration/test_ui_smoke.py`. One `feat` commit per step, version
assigned at commit time.
