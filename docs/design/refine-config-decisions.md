# Configuration refactoring decisions

## External merge dependency — rejected

The recommendation to adopt `deepmerge` was not accepted. Configuration merging here needs only
one deterministic rule: recursively merge mappings and replace every other value, including lists.
The local implementation is small, typed, cycle-tested, and avoids adding a runtime dependency for
behavior that would still require project-specific policy and tests.

## Removing public profile files — rejected

Existing profile paths are referenced by CLI examples, scripts, tests, Docker, and user automation.
Deleting them or replacing them with an implicit environment switch would be a breaking and less
reproducible interface. They are retained as tiny hierarchical overrides; the Turkish benchmark now
extends the common benchmark profile, resolving duplication without hiding artifact paths.

## Profile directory move — deferred for compatibility

The existing `config/application-*.yaml` names remain stable. Their contents now implement the
recommended base-plus-overrides model. A later major version can move them under `profiles/` with a
deprecation window, but directory layout alone does not justify breaking documented paths now.
