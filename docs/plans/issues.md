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

## Recording-split persona ids can drift across reruns

`enrollment-and-persistence.md` now documents the caveat: split-registration persona
ids (`544111_s1`, `544111_s2`, …) follow the **speech-duration ranking** of the diarized
speakers, and a rerun appends references to ids owned by the same recording. If a rerun's
clustering changes the ranking, the new first-ranked person is merged into the previous
`_s1` — a data-integrity risk rather than a documentation gap.

**Resolution needed:** freeze the persona→id assignment after the first run (a new cluster
maps to a new unique id, never to an existing one), or anchor the clusters to the
previously stored reference/sub-centre embeddings before assigning deterministic ids.
Implementing either is a code change and needs an owner decision.

## Two scoring version lines could be unified

The FAISS index metadata carries `scoring_version=3` (retrieval index format), while the
calibration artifact fingerprints `scoringVersion=2` (calibration scope). The docs now state
explicitly that these are two independent counters bumped independently. Invalidation is
correct today, but one unified scoring version would be simpler to reason about.

**Resolution needed:** either bump `calibration.SCORING_VERSION` to 3 and document the
change, or accept the two lines and keep the explicit note in
`similarity-and-search.md`.
