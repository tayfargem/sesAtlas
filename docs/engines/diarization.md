# Diarization and multiple speakers

Status verified: 0.120.2 working tree (2026-10-20)

## Purpose

Diarization splits a recording into temporally homogeneous speaker segments and answers the
**within-recording** half of "who spoke when?". Labels such as `SPEAKER_00` are not real
identities. A real external ID only appears after each temporary speaker centroid is searched
against the registered profiles.

## Current sherpa-onnx pipeline

`SherpaOnnxDiarizer` uses two models:

1. pyannote segmentation 3.0 ONNX: speaker activity and segmentation.
2. 3D-Speaker ERes2Net ONNX: speaker embedding for clustering.

Sherpa-ONNX offline diarization runs the segmentation, embedding extractor and fast
clustering components under a single config. Official API:
[sherpa-onnx Offline Speaker Diarization](https://k2-fsa.github.io/sherpa/onnx/c-api/html/speaker_diarization.html).

The implementation runs with configurable `min_duration_on` (default `0.3` seconds),
`min_duration_off` (default `0.5` seconds), `min_cluster_duration` (default `0.5` seconds),
and the YAML clustering threshold.

Post-clustering refinement (`sa_core.diarization.refine`) automatically merges contiguous
same-speaker intervals and prunes spurious short artifact clusters (< `min_cluster_duration`)
into the dominant valid cluster to eliminate noise-induced speaker splits.

## Speaker count

- When `expected_speakers` is given it becomes `num_clusters` directly.
- When it is not given, `num_clusters=-1` and threshold-based clustering runs
  (`diarization.clustering_threshold`, default `0.5`).
- If it has more than `max_speakers` (default `4`), it bounds clustering to the maximum
  cluster count.
- Single-pass natural threshold clustering avoids forced over-splitting of solitary speakers.

`min_speakers` (default `1`) is a validated bound, not a clustering floor: the configuration
model enforces `min_speakers <= max_speakers` and, when `expected_speakers` is set, that it
lies between them, but `min_speakers` is never passed to the diarizer. Only `max_speakers`
caps the cluster count. A profile that sets `min_speakers: 2` (for example the call-center
profile) therefore documents intent without changing the clustering run.

These bounds are guardrails that feed domain knowledge into clustering, not quality
guarantees.

## Long-recording ceiling

`diarization.max_stream_seconds` (default `0` = unlimited) bounds how long a single stream
may enter diarization. Because sherpa offline diarization over the whole file is the heaviest
native step, a stream that exceeds the ceiling skips diarization and is segmented with the VAD
speech intervals (under the stream label); the operation does not break, and a note is added
to `processing.warnings`. This is especially valuable for long GSM recordings read from disk.

## VAD and the timeline

The diarizer receives the full mono waveform. When VAD is enabled, the diarization result is
afterwards intersected with the VAD speech intervals. This ordering avoids merging VAD
segments and breaking the original time coordinates.

## Overlap

`overlap_detection=true` keeps sherpa's overlapping segments. When it is off, the pipeline
produces atomic intervals from the segment boundaries and assigns each interval:

1. to the label with the longest total surrounding speech,
2. on ties, to the alphabetically/stable speaker label.

This is deterministic but loses the real overlap information.

## Stereo channel separation

When the channel decision splits stereo into per-channel streams (the mechanism is in
[audio.md](audio.md#channel-decision)) diarization is skipped — the channels are already a
physical speaker separation. Where the two microphone/telephone sides are correctly written to
the channels this is more reliable than clustering; on mixed stereo music or shared-room
microphones the assumption may not hold.

For call-center recordings the recommended path is the opposite — see the
[call-center profile](../architecture/configuration.md), which disables channel separation,
merges stereo to a single stream with windowed energy selection, and leaves separating the
speakers to diarization, so a channel swap during transfer or multiple people on one channel
(a robot plus an operator) cannot corrupt the identity decision.

## Alternatives

| Alternative | Approach | When to consider it |
|---|---|---|
| pyannote.audio pipeline | Segmentation + embedding + clustering, rich ready-made pipeline | If GPU, Hugging Face access conditions and domain calibration are acceptable |
| NVIDIA NeMo MSDD | MarbleNet VAD + TitaN + Multi-Scale Diarization Decoder | Short turns matter and a GPU/NeMo environment exists |
| 3D-Speaker diarization recipe | VAD, segmentation, embedding, clustering and optional overlap | End-to-end standardization with the ModelScope ecosystem is wanted |
| EEND / EEND-EDA | Neural end-to-end estimation of speaker activities | Overlap-heavy meetings; higher training and inference cost |
| Spectral/AHC clustering | Classic clustering of speaker embeddings | When components must be tuned separately and clustering must be explainable |

The official 3D-Speaker repository explains that the diarization pipeline consists of VAD,
segmentation, embedding, clustering and optional overlap components:
[modelscope/3D-Speaker](https://github.com/modelscope/3D-Speaker).

## Measurement

With RTTM ground truth, DER should be measured with its speaker confusion, missed speech and
false alarm components. Even with high identification accuracy the diarization boundaries can
be wrong; the two metrics must be reported separately.
