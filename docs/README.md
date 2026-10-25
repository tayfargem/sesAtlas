# Documentation

This folder explains not only how the application runs, but why each decision was made and which alternatives were available. **Code is always the final source of truth**; the **current
implementation** and **alternative design** statements in these documents are deliberately kept distinct.

Documentation is written in **English**. UI text shown to operators is localised — Turkish by default, English available from the left-panel language switch — while the machine-facing surface (API
fields, config keys, job states, code identifiers) is English and untranslated. See [interface/ui-standard.md](interface/ui-standard.md) rule 10 and §4a.

## How to read this documentation

| If you want to | Read |
|---|---|
| Understand the whole system | [architecture/architecture.md](architecture/architecture.md) |
| Change how something behaves | The matching file in [engines/](engines/README.md) |
| Add or change an endpoint or screen | [interface/api-and-ui.md](interface/api-and-ui.md) |
| Work on the browser UI | [interface/ui-standard.md](interface/ui-standard.md) first — it is binding |
| Run benchmarks or manage models | [operations/](operations/README.md) |
| Know what is currently broken or missing | [operations/known-limitations.md](operations/known-limitations.md) |
| See what is planned but not built | [plans/](plans/README.md) |
| Install or upgrade | [../INSTALL.md](../INSTALL.md) |

## Clusters

| Cluster | Contents |
|---|---|
| [`architecture/`](architecture/README.md) | Layers, pipeline, service construction, configuration profiles |
| [`engines/`](engines/README.md) | One document per engine: audio/VAD, diarization, STT, TTS, emotion, embeddings, search, identification, enrollment |
| [`interface/`](interface/README.md) | REST API, web screens, the binding UI standard, delivered UI scope |
| [`operations/`](operations/README.md) | Benchmarks, datasets, artifact inventory, known limitations, engineering lessons |
| [`plans/`](plans/README.md) | Work that is designed but **not yet implemented** |

## Current implementation

| Topic | Document | Relevant code |
|---|---|---|
| End-to-end architecture | [architecture/architecture.md](architecture/architecture.md) | `sa_speaker/speaker_engine.py`, `sa_core/types.py`, `sa_app/config/` |
| Configuration profiles and overrides | [architecture/configuration.md](architecture/configuration.md) | `config/`, `sa_app/config/loader.py` |
| Default parameters and models reference | [architecture/default-parameters-and-models.md](architecture/default-parameters-and-models.md) | `config/base.yaml`, `sa_app/config/assembly.py` |
| Audio loading, transcoding and channels | [engines/audio.md](engines/audio.md) | `sa_core/audio/` |
| Voice activity detection (VAD) | [engines/vad.md](engines/vad.md) | `sa_core/vad/` |
| Speaker embeddings and models | [engines/speaker-embeddings.md](engines/speaker-embeddings.md) | `sa_speaker/embedding/`, `sa_speaker/enrollment/centroids.py` |
| Speaker embedding pipeline and query architecture | [speaker-embedding-pipeline.md](speaker-embedding-pipeline.md) | `sa_speaker/embedding/`, `sa_speaker/search/`, `sa_speaker/matching.py` |
| Cosine similarity and vector search | [engines/similarity-and-search.md](engines/similarity-and-search.md) | `sa_speaker/search/`, `sa_core/utils/normalization.py` |
| Recovering from a stale FAISS index | [engines/faiss-index-recovery.md](engines/faiss-index-recovery.md) | `sa_speaker/search/factory.py` |
| Identification and verification decisions | [engines/identification-and-verification.md](engines/identification-and-verification.md) | `sa_speaker/identification.py` |
| Multi-speaker diarization | [engines/diarization.md](engines/diarization.md) | `sa_core/diarization/`, `sa_speaker/speaker_engine.py` |
| Speech emotion recognition | [engines/speech-emotion-recognition.md](engines/speech-emotion-recognition.md) | `sa_emotion/`, `sa_app/benchmark/emotion.py` |
| Speech to text | [engines/speech-to-text.md](engines/speech-to-text.md) | `sa_stt/` |
| Text to speech | [engines/text-to-speech.md](engines/text-to-speech.md) | `sa_tts/` |
| Enrollment and SQLite | [engines/enrollment-and-persistence.md](engines/enrollment-and-persistence.md) | `sa_speaker/enrollment/`, `sa_speaker/persistence/` |
| REST API, web screens and settings | [interface/api-and-ui.md](interface/api-and-ui.md) | `sa_app/api/`, `sa_app/ui/` |
| UI standard and prohibitions | [interface/ui-standard.md](interface/ui-standard.md) | `sa_app/ui/templates/`, `sa_app/ui/static/` |
| Benchmarks and datasets | [operations/benchmark-and-datasets.md](operations/benchmark-and-datasets.md) | `sa_app/benchmark/`, `scripts/` |
| Known limits and open technical debt | [operations/known-limitations.md](operations/known-limitations.md) | The whole application |
| Inventory of large undownloaded files | [operations/artifacts.md](operations/artifacts.md) | `scripts/download_models.py` |
| Engineering lessons | [operations/lessons-learned.md](operations/lessons-learned.md) | — |

## Conventions

- **One fact, one home.** A decision is documented in the cluster that owns it. Other
  documents link to it instead of restating it.
- **Code identifiers are never translated.** Config keys, API fields, routes, job states,
  module and file names appear exactly as in the code.
- **Status stamps.** Reference documents carry a `Status verified:` line naming the release
  they were last checked against. Update it when you change the document.
- **Live task list.** The current work list is `docs/plans/TODO.md`, one checkbox per open
  item; completed findings live in the git history, not in a separate notes folder.
- **Plans are not current state.** Anything in `plans/` is unimplemented. If code and a plan
  disagree, the code is right and the plan is stale.

## End-to-end flow

```mermaid
flowchart LR
    A["Audio file"] --> B["Loading and float32 conversion"]
    B --> C["Duration, resampling and channel decision"]
    C --> D["VAD: speech intervals"]
    D --> E{"Diarization enabled?"}
    E -- No --> F["Single stream / channel groups"]
    E -- Yes --> G["Speaker segments and clustering"]
    F --> H["Segment embeddings"]
    G --> H
    H --> I["Normalized centroid"]
    I --> J["NumPy or FAISS cosine search"]
    J --> K["Threshold + Top1/Top2 margin"]
    K --> L["MATCH or UNKNOWN"]
```

## Terminology

- **VAD:** extracts the time intervals in which human speech occurs; it does not say *who*
  is speaking.
- **Embedding:** a fixed-length numeric representation learned from a speaker's voice. It is
  not composed of explicit fields such as age, gender or an identity number.
- **Enrollment:** building a profile centroid from the references belonging to one person.
- **Identification:** searching which registered person a voice belongs to.
- **Verification:** testing whether a voice belongs to one specific claimed person.
- **Diarization:** answering "who spoke when?" with temporary speaker labels.
- **Cosine similarity:** the similarity of two embedding directions; it is not a probability
  or a confidence percentage.
- **SER:** predicting the emotion class perceived from the acoustic properties of speech; it
  is not text sentiment analysis or psychological diagnosis.
