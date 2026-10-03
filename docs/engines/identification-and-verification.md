# Speaker identification and verification

Status verified: 0.91.1 working tree (2026-10-03)

## Three different problems

| Operation | Question | Comparison |
|---|---|---|
| Enrollment | "How is a reference profile built for this person?" | Multiple references are combined among themselves |
| Identification | "Who in the catalog does this voice belong to?" | The query is searched against all active profiles |
| Verification | "Does this voice belong to the claimed person?" | The query is compared with one specified profile only |

## Open-set identification

`SpeakerIdentifier` first asks the backend for `top_k` candidates. While `open_set=true`,
the decision order is:

1. With no candidates: `UNKNOWN / NO_CANDIDATES`.
2. When the Top-1 score is below `similarity_threshold`: `UNKNOWN / BELOW_THRESHOLD`.
3. When there are at least two candidates and `top1 - top2` stays below
   `min_top1_top2_margin`: `UNKNOWN / INSUFFICIENT_MARGIN`.
4. When both conditions pass: `MATCH` with the Top-1 speaker ID.

With a single candidate the margin condition is not applied. `open_set=false` is closed-set
mode and always picks Top-1 when a candidate exists; it is not recommended for user-facing
loads because it can force an out-of-catalog person onto an identity.

```mermaid
flowchart TD
    A["Query embedding"] --> B["Top-K cosine search"]
    B --> C{"Any candidates?"}
    C -- No --> U1["UNKNOWN: NO_CANDIDATES"]
    C -- Yes --> D{"Top-1 above threshold?"}
    D -- No --> U2["UNKNOWN: BELOW_THRESHOLD"]
    D -- Yes --> E{"Two candidates and small margin?"}
    E -- Yes --> U3["UNKNOWN: INSUFFICIENT_MARGIN"]
    E -- No --> M["MATCH"]
```

## Per-metric threshold profiles

The threshold and margin are not bound to a single value: `identification.metric_profiles`
and `verification.metric_profiles` keep a separate `similarity_threshold` (and for
identification also a `min_top1_top2_margin`) per metric. Defaults:

| Metric | `similarity_threshold` | `min_top1_top2_margin` |
|---|---:|---:|
| `cosine` | 0.70 | 0.05 |
| `l2` | 0.613 | 0.03 |
| `hamming` | 0.70 | 0.05 |
| `hybrid` | 0.82 | 0.03 |

The top-level `identification.similarity_threshold` / `min_top1_top2_margin` keys are the
cosine contract and are kept for backward compatibility: with `cosine` selected these keys
are read, the other metrics take their value from their own profile. The benchmark
dashboard's threshold/margin fields fill from the selected metric's stored profile, and
editing it updates only that metric's profile (see
[../interface/api-and-ui.md](../interface/api-and-ui.md)). A matching calibration artifact
overrides all of them at startup — see
[similarity-and-search.md](similarity-and-search.md).

## Verification

Verification does not search the catalog. The requested `speaker_id + model_key` profile is
taken from SQLite, the query and the profile are re-normalized, and the dot product / cosine
is computed:

```text
similarity >= verification.similarity_threshold  ->  ACCEPT
similarity <  verification.similarity_threshold  ->  REJECT
```

Identification and verification thresholds should stay separate; the business risks differ.
For example, in access control a false accept (FAR) matters more, while in a personalization
application a false reject (FRR) may matter more.

## Single- and multi-speaker contract

- `/v1/identify`, `/v1/verify`, `/v1/embed` and enrollment expect a single speaker stream.
- When stereo channel separation or another cause produces more than one stream, these
  endpoints raise an error.
- For every speaker result in one recording, use `/v1/process`.
- Diarization produces temporary `SPEAKER_00` labels; identification tries to match them
  against registered external IDs.

## Error sources

- Very short speech or VAD cutting too much
- Simultaneous speech with a wrong overlap resolution
- Different microphone, room or codec between enrollment and test
- Emotion, illness, whisper and very different speaking styles
- A small Top1–Top2 margin among same-family/similar voices
- A mismatch between the training language/domain and the target Turkish/telephone data
- A wrong model profile or a stale index revision

These effects must not be hidden by converting the score on the UI into a probability. The
raw score, the decision reason and the model used stay observable.

## Score calibration

While `search.score_calibration` is disabled, raw scores are compared against the threshold
directly. When enabled, scores are mapped into the probability range with Platt scaling,
which makes open-set decisions more interpretable — but the calibration parameters must be
determined on domain-specific validation data. The contract, the per-metric profiles and the
startup calibration artifact are documented in
[similarity-and-search.md](similarity-and-search.md).

## Package boundary

See [README.md](README.md#package-boundary-and-the-speakerengine-facade) for the
`sa_speaker` package boundary and the `SpeakerEngine` facade.
