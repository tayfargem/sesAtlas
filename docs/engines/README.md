# Engines

One document per engine, named to match the package separation
(`sa_core`, `sa_speaker`, `sa_stt`, `sa_emotion`, `sa_tts`) in
[../plans/engine-split.md](../plans/engine-split.md). The split is landing in phases: `sa_core`
and the `sa_app` host layer already exist, and the engines move out of the legacy
`speaker_recognition` package phase by phase. Until a phase lands, the code for that engine
still lives in `src/speaker_recognition/`; the document names already point at the target
package. See the `Paket sınırı` section of each engine document for what that engine is
allowed to import.

| Engine | Document | Covers |
|---|---|---|
| `sa_core` | [audio-and-vad.md](audio-and-vad.md) | Audio loading, resampling, channel handling, voice activity detection |
| `sa_core` | [diarization.md](diarization.md) | Speaker segmentation, channel semantics, clustering |
| `sa_stt` | [speech-to-text.md](speech-to-text.md) | Turkish speech-to-text providers, models, output layout |
| `sa_emotion` | [speech-emotion-recognition.md](speech-emotion-recognition.md) | Acoustic emotion and sentiment analysis, SER benchmark |
| `sa_speaker` | [speaker-embeddings.md](speaker-embeddings.md) | Embedding models, feature extraction, normalization |
| `sa_speaker` | [similarity-and-search.md](similarity-and-search.md) | Cosine similarity, vector search backends, metrics |
| `sa_speaker` | [identification-and-verification.md](identification-and-verification.md) | Threshold and margin decisions, MATCH/UNKNOWN semantics |
| `sa_speaker` | [enrollment-and-persistence.md](enrollment-and-persistence.md) | Enrollment, centroid aggregation, SQLite schema, source transfer |
| `sa_speaker` | [faiss-index-recovery.md](faiss-index-recovery.md) | Recovering from a stale or incomplete FAISS index |

These documents describe **current implementation**. Alternative designs under
consideration are labelled as such inside each file.

How the engines are wired together is in
[../architecture/architecture.md](../architecture/architecture.md); what is still broken or
missing is in [../operations/known-limitations.md](../operations/known-limitations.md).
