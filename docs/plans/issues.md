# Documentation vs implementation issues

Found during the 0.89.1 documentation review (2026-10-02): statements the documentation
makes that the repository does not satisfy. These are conflicts between documented
claims and actual state; each needs an owner decision before it is closed. Items here
are resolved by either changing the code/docs to match the claim or restating the
claim to match reality — then removing the entry in the same commit.

## `Status verified:` stamps exist on one document only

`docs/README.md` (Conventions) states: *"Reference documents carry a `Status verified:`
line naming the release they were last checked against."* After the 2026-10-02
English translation pass, `operations/known-limitations.md` carries the stamp, but
the other reference documents in `architecture/`, `engines/` and `interface/` do not.

**Why it matters:** the convention is presented as an enforced practice, so readers
may trust that every document's accuracy was stamped against a release when it was
not.

**Resolution needed:** either add a `Status verified:` line to each reference
document in `architecture/`, `engines/` and `interface/` (and keep it updated), or
drop the convention from `docs/README.md`.
