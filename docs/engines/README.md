# Engines

One document per capability area. The documents cover `sa_core`, `sa_speaker`, `sa_stt`,
`sa_emotion` and `sa_tts`. The package import rules are stated once, in
"Package boundary and the `SpeakerEngine` facade" below; they are enforced by
`tests/unit/test_architecture_boundaries.py`, not by convention. See
[../architecture/architecture.md](../architecture/architecture.md) for how the packages fit
together.

| Engine | Document | Covers |
|---|---|---|
| `sa_core` | [audio-and-vad.md](audio-and-vad.md) | Audio loading, resampling, channel handling, voice activity detection |
| `sa_core` | [vad-providers.md](vad-providers.md) | VAD backend comparison (FireRedVAD/Silero/pyannote/WebRTC) and benchmark data |
| `sa_core` | [diarization.md](diarization.md) | Speaker segmentation, channel semantics, clustering |
| `sa_stt` | [speech-to-text.md](speech-to-text.md) | Turkish speech-to-text providers, models, output layout |
| `sa_tts` | [text-to-speech.md](text-to-speech.md) | Turkish text-to-speech (Antalia-2 Mini), output layout, licensing |
| `sa_emotion` | [speech-emotion-recognition.md](speech-emotion-recognition.md) | Acoustic emotion and sentiment analysis, SER benchmark |
| `sa_speaker` | [speaker-embeddings.md](speaker-embeddings.md) | Embedding models, feature extraction, normalization |
| `sa_speaker` | [similarity-and-search.md](similarity-and-search.md) | Similarity metrics, vector search backends, calibration |
| `sa_speaker` | [identification-and-verification.md](identification-and-verification.md) | Threshold and margin decisions, MATCH/UNKNOWN semantics |
| `sa_speaker` | [enrollment-and-persistence.md](enrollment-and-persistence.md) | Enrollment, centroid aggregation, SQLite schema, source transfer |
| `sa_speaker` | [faiss-index-recovery.md](faiss-index-recovery.md) | Recovering from a stale or incomplete FAISS index |

These documents describe **current implementation**. Alternative designs under
consideration are labelled as such inside each file.

How the engines are wired together is in
[../architecture/architecture.md](../architecture/architecture.md); what is still broken or
missing is in [../operations/known-limitations.md](../operations/known-limitations.md).

## Package boundary and the `SpeakerEngine` facade

Every speaker-engine part described in [speaker-embeddings.md](speaker-embeddings.md),
[similarity-and-search.md](similarity-and-search.md),
[identification-and-verification.md](identification-and-verification.md) and
[enrollment-and-persistence.md](enrollment-and-persistence.md) lives in the `sa_speaker`
package and builds only on `sa_core`; it never imports another engine or the host layer. The
headless entry point of the engine is the `SpeakerEngine` facade class:

```python
from sa_speaker import create_speaker_engine

engine = create_speaker_engine(config)  # config: SpeakerSettings
result = engine.process("call.wav")  # ProcessingResult
engine.verify("call.wav", "SPK_001")  # VerificationResult
engine.diarize("call.wav")  # list[DiarizedSegment]
engine.enroll("SPK_002", ["a.wav", "b.wav"])  # EnrollmentResult
engine.rebuild_index()  # after catalog changes
engine.close()
```

`create_speaker_engine` is the engine's own composition root (repository, embedder, search
backend, enrollment service). The host layer (`sa_app`) adds emotion, speech-to-text and the
API on top of the same engine; it never re-implements them. The `SpeakerPipeline` name is
kept as an alias of `SpeakerEngine` so pre-split import paths keep resolving.

The configuration surface is a structural protocol (`sa_speaker.config.SpeakerSettings`): the
engine does not have to import the `ApplicationConfig` that assembles the sections.
`tests/unit/test_architecture_boundaries.py` and `tests/unit/test_engine_import_isolation.py`
verify the boundary and importability without heavy backends.
