# SesAtlas UI/UX review

## Assessment

SesAtlas already has strong operational foundations: persistent tab state, accessible tab semantics, theme support, job progress, audio playback, and explicit error states. The main usability issue is not missing capability; it is discoverability. The workspace presents five peer-level destinations, although most operators follow a three-step path: prepare audio, register speakers, then analyze.

## Critical issues

1. **The primary path is implicit.** “Kaynaklar”, “Kayıt”, and “Analiz” are the real task flow, but the UI does not explain their order. New users must infer it.
2. **Maintenance tasks compete with the main task.** “Katalog” and “Bütünlük” are valuable, but visually equal to the core workflow and increase first-screen cognitive load.
3. **The workspace lacks persistent context.** After switching tabs, there is no compact indication of what the current step is or what should happen next.
4. **The interface is information-dense.** Large forms, technical settings, and result diagnostics appear together. Defaults should carry the common case; advanced controls should remain secondary.
5. **System status is too detached from action.** The service indicator exists, but it should be read as readiness for the current workflow rather than as a generic infrastructure signal.

## Refinement delivered

The workspace now adds a compact, keyboard-accessible three-step workflow strip. It mirrors the existing tab state, keeps deep links and legacy panels intact, and gives each step a plain-language outcome. Maintenance areas remain available as secondary tabs instead of being removed or hidden.

The workspace also supports a persisted TR/EN language switch. Localization is presentation-only: API routes, payload fields, configuration keys, job states, and backend terminology remain English and unchanged.

## Recommended next iteration

- Make the analysis panel default to one “quick analyze” path, with advanced metric/model controls collapsed.
- Show source readiness and catalog coverage beside the primary action, not only inside separate panels.
- Add a recent-result summary to the workspace so users can resume without opening the dashboard.
- Keep technical diagnostics available on demand and preserve the current detailed benchmark view for expert users.
