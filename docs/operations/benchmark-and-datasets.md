# Benchmark, calibration and datasets

Status verified: 0.129.0 working tree (2026-11-24)

## How the multi-model benchmark works

`benchmark/comparison.py` groups the enrollment manifest by speaker ID. For every model:

1. It deep-copies the main config.
2. It selects the model provider.
3. It creates a separate SQLite, FAISS and enrollment path in a temporary directory.
4. It rebuilds the profiles from the same reference files.
5. It runs the same test manifest.
6. It closes the temporary service and moves on to the next model.

The application's real database is never touched. This isolation is mandatory because the models use different embedding spaces.

## Reported metrics

- `top1Accuracy`: the correct top-1 rate over the known tests.
- `knownRecall`: the rate at which a known speaker is correctly accepted as MATCH.
- `unknownRejectionRate`: the rate at which out-of-catalog examples come back UNKNOWN.
- `falseIdentificationRate`: the rate at which out-of-catalog examples get assigned to a
  wrong identity.
- `processingErrors`: the number of files that produced no result because they were short,
  silent or invalid.
- `processingErrorRate`: the ratio of file-level processing errors to the total rows.
- `p50/p95/p99`: per-file latency percentiles.
- `RTF`: processing time / audio duration; below 1 is faster than real time.
- `filesPerSecond`, `audioSecondsPerSecond`: throughput.
- FAR/FRR/EER: from the same/different verification trial scores.

Accuracy alone is not enough. The unknown rate, the enrollment/test speaker split, the file duration and the threshold must live in the same report.

Every top-level benchmark call creates a single atomic JSON record under `benchmark.history_directory`. The record contains the start/end times, the total duration, the absolute path/SHA-256/row and
column scope of the test and enrollment manifests, the full config used and the raw report. `/ui/admin/benchmarks` reads these records through `GET /v1/benchmarks` to show the accuracy, p95 latency,
RTF, throughput and error rates. The history table carries the model, the file count, the top-1 success and the unknown-rejection columns for every run; clicking a record opens the
`/ui/admin/benchmarks/{id}` detail page (scores, run settings, data coverage, per-speaker results, confusions, unreadable files, raw report). The same screen starts a new benchmark run with the
dataset selection and the metric/threshold/margin settings; the run moves forward live as a background job card and adds a new record to the history list when it finishes. Records can be deleted from
the history table, and the ones moved to the trash section can be restored.

An active folder data source also appears on the benchmark history screen as a synthetic manifest option. The first folder level is the speaker ID, and the supported audios under it are treated as
test examples. This quick flow produces only `is_known=true` rows; hence it measures top-1/known recall and processing health, not unknown rejection/FAR. For open-set evaluation a CSV manifest that
explicitly contains unknown records must be used.

Use the new "Scope" field to narrow the run scope: **Full run** runs every record (default), **Filtered sample** first applies the duration/size filters and then picks from the rest. The limit type is
selectable: at most N files per speaker, at most M files in total, or stop when the collected audio reaches N seconds in total. The selection strategy (longest, median length, first N by name)
determines the order after filtering; the order is applied evenly across speakers per the limit type. The same options can be posted via `configuration.scope` under `POST /v1/benchmarks/run`.

## Full VoxForge-Turkish CPU run

The results of the full 845-row run are a reference only for this data split, threshold and device. 11 short/silent records produced no result; they were counted as file errors for all three models
and the benchmark continued with the remaining records.

| Model | Top-1 / known recall | Unknown rejection | False identification | Processing errors | Duration | p50 | Files/s |
|---|---:|---:|---:|---:|---:|---:|---:|
| CAM++ | 0.9422 | 0.9412 | 0.0000 | 11 (1.30%) | 186.32 s | 211.5 ms | 4.54 |
| ReDimNet2-B2 | 0.9081 | 0.9412 | 0.0000 | 11 (1.30%) | 281.22 s | 320.4 ms | 3.00 |
| ECAPA | 0.7985 | 0.9412 | 0.0000 | 11 (1.30%) | 426.84 s | 496.3 ms | 1.98 |

In this run CAM++ gave both the highest known-speaker accuracy and the highest throughput. The false identification rate was zero for all three models. The unknown-rejection value not being 1.0 and
the processing errors being reported separately mean the success rate should not be read on its own. The results do not prove overall model superiority; threshold, speaker selection, audio length and
CPU model change the outcome.

`reports/benchmark.csv` and `reports/benchmark.json` are reproducible work outputs and stay out of Git. This small summary and the artifact-producing method are kept in the source documentation.

## Manifest formats

Real manifests containing machine-specific absolute paths are not kept in the Git repository. Templates:

- `data/manifests/enrollment.example.csv`
- `data/manifests/test.example.csv`
- `data/manifests/trials.example.csv`

Real CSVs stay out of Git by the `data/manifests/*.csv` rule. For a shareable experiment, manifest paths must be generated relative to the repo root; the audio files must be sourced from an authorized
repository.

## Datasets in use

### LibriSpeech `train-clean-5`

A small clean English subset from OpenSLR 31. The directory layout has a speaker ID and is suitable for producing a speaker recognition smoke/benchmark manifest. Because it is read-aloud text data it
does not represent real telephone/call-center conditions.

Source: [OpenSLR 31](https://www.openslr.org/31/)

### VoxForge Turkish

A Turkish identification experiment has been prepared using Turkish speaker folders/session names. `scripts/download_voxforge_turkish.py` writes the archive URLs and SHA-256 values into a local
`download-manifest.json`. Speaker names are user handles; they must not be treated as real identities. The licence and every session's distribution terms must be rechecked.

### Google FLEURS `tr_tr`

It provides Turkish audio, text, example counts and a gender field; the published TSV schema has no verified `speaker_id`. The ID on each row is the example-record ID; values like `192960` are the
audio example count, not a person identity. So it can drive ASR/language/ audio robustness tests but no ground-truth speaker identification or verification metric can be produced from it.

The source revision and archive hashes are in [artifacts.md](../operations/artifacts.md).

## Mounting external data folders

Machine-specific absolute paths and paths that escape the repo are not written to Git. Large audio datasets do not enter the repo; every developer sets up the symlinks below on their own machine
(adjust the path to your machine):

```bash
ln -s /your/path/ses_kayitlari data/ses_kayitlari
ln -s /your/path/Voxforge\ Turkish/voxforge_a48 data/voxforge_a48
```

- `data/ses_kayitlari` → the external root that holds the call/GSM recordings. This name is
  not read from a fixed path in the application code; it is added in the user interface as a
  data source.
- `data/voxforge_a48` → the extracted VoxForge Turkish `a48` archive.
  `scripts/generate_speaker_manifest.py` runs with `--root data/voxforge_a48` by default.

Both names are in `.gitignore`; when the repo is opened on a new machine these symlinks do not exist and a missing folder is reported in an understandable way when used (e.g. the manifest generator
exits with `Root does not exist`).

## Correct data split

- The same audio file must not appear in both enrollment and test.
- Different recordings of the same speaker must be used.
- Unknown speakers must not appear in the enrollment catalog at all.
- The threshold calibration speakers must be separated from the final test speakers.
- Content leakages such as the repetition of the same book/sentence must be checked.
- The file list and decision parameters must stay fixed in the model comparison.

## Calibration and verification matrix

The cosine/L2/hamming/hybrid thresholds must be calibrated per model and per data domain. Separate same/different trial sets and a target-FAR report are needed for Turkish telephone, far microphone,
codec and noise. The minimum recommended coverage:

| Axis | Minimum subsets | Main metric |
|---|---|---|
| Channel | mono, real dual-channel, crosstalk | false split / identity accuracy |
| Codec | PCM16, G.711 A/μ-law, Opus | EER, target FAR threshold |
| Noise | clean, 10 dB, 0 dB | EER, no-speech rate |
| Duration | 1, 3, 10, 30 s of speech | EER, latency/RTF |
| Session | same device, different device/day | EER |
| Unknown | similar gender/language + different domain | FAR, unknown rejection |
| SER | clean/telephone/noise, overlap | macro-F1, calibration error |

The matrix must be run with a speaker-disjoint calibration/test split; the threshold must not be learned from the final test set. The full list of open experiment risks is in
[known-limitations.md](../operations/known-limitations.md).

## Language and domain

Speaker embeddings aim to be text-independent, but they are not fully language/domain independent either. A model result on English VoxCeleb/LibriSpeech should not be generalized directly to Turkish
telephone audio. Turkish clean recordings, the Turkish telephone codec, the far microphone and the noise subsets should be reported separately.

## Stereo channel-role evaluation (IVR vs. coin flip)

`scripts/evaluate_channel_role.py` (backed by `sa_app.benchmark.channel_role`) evaluates `sa_speaker.channel_role.detect_our_channel` on a labelled stereo manifest (`path,our_channel,split,has_transfer`; see `data/manifests/channel-role.example.csv`). It reports correct, wrong, and undetermined rates alongside analytical coin-flip baselines (both full-coverage 50/50 guessing and matched-coverage 50/50 guessing on decided calls), Wilson 95% confidence intervals, an exact one-sided binomial p-value against chance, and an undetermined reason breakdown. Thresholds (`channel_role.min_score`, `channel_role.min_margin`) must be tuned on a `calib` split and reported on a held-out `test` split; see `docs/plans/data-request.md` for the un-trimmed stereo recording requirements.
