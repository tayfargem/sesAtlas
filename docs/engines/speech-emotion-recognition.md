# Acoustic emotion analysis (SER)

Status verified: 0.126.12 working tree (2026-10-23)

## Implemented method

SesAtlas uses the local Emotion2Vec+ classifier through FunASR. The CPU profile selects the `emotion2vec_plus_base` model, the high-capacity profile `emotion2vec_plus_large`. The external contract
returns nine classes: `angry`, `disgusted`, `fearful`, `happy`, `neutral`, `other`, `sad`, `surprised`, `unknown`. Because some tokens in the inspected Base and Large snapshots are `unuse_*`, unsupported
fine-grained classes are normalized under zero/`unknown`. Ambiguous or low-confidence outputs below `emotion.confidence_threshold` (default: 0.0) fall back to `unknown` emotion and `uncertain` sentiment.
Each track exposes both a time-weighted `summary` and transient `peak_emotion` / `peak_emotion_score` to capture acute emotional spikes.

This output does not prove the opinion in the spoken text or the speaker's real mental state. The `sentiment` field in the API is derived only from this acoustic mapping:

- positive: happy
- negative: angry, disgusted, fearful, sad
- neutral: neutral
- uncertain: surprised, other, unknown

## Setup and offline model

```powershell
python scripts/install_project.py
python -m sa_app.cli.main --config config/base.yaml emotion call.wav
```

This setup downloads the default Emotion2Vec+ Base, CAM++ and FireRedVAD snapshots together with the SER dependencies. To prepare only the SER models use `--skip-dependencies --models ser`.

To also download the Large model or prepare both profiles:

```powershell
python scripts/install_project.py --skip-dependencies --models emotion2vec_plus_large
python scripts/install_project.py --skip-dependencies --models ser
```

The downloader uses fixed Hugging Face revisions and writes the file SHA-256 values into `models/model-manifest.json`. Inference uses a local folder and `disable_update=True`; it does not download
models at run time.

## API and the live telephone stream

`POST /v1/emotion` accepts the multipart `audio_file` field. The result contains a summary per channel or diarization label and a timeline with a 10-second window / 5-second step. `POST /v1/process`
returns the same result in an additional `emotion` field when SER is enabled.

Existing WebSocket clients are unchanged. Periodic results require a clear opt-in:

```text
ws://127.0.0.1:8000/v1/stream?emotion=true
```

The first `emotion` event arrives at the 10th second, the next ones in 5-second steps. Events carry per-channel scores. If processing lags behind inference, the pending old window is dropped and
reported in the `droppedWindows` field. Note the boundary behaviour: periodic WebSocket events only fire at window edges, so a stream shorter than one window (`emotion.window_seconds`, default 10 s)
produces **no** periodic event. The REST `POST /v1/emotion` endpoint is the short-clip path — it still returns a single partial window when the stream has at least `emotion.min_speech_seconds`
(default 1 s) of speech.

## CREMA-D telephone smoke test

```powershell
python scripts/download_ser_samples.py
python -m sa_app.cli.main --config config/base.yaml `
  --set embedding.provider=fake --set search.enabled=false `
  ser-benchmark --manifest data/ser-smoke/manifest.csv --output reports/ser-smoke.json
```

The downloader verifies 12 fixed files for six emotions from two CREMA-D speakers by checksum and produces a 36-row manifest under clean, G.711 A-law and G.711 mu-law conditions. This small,
artificial dataset is only a wiring and telephone-codec smoke test, not a production-accuracy claim.

The report contains accuracy, balanced accuracy, macro-F1, per-class metrics, the confusion matrix, sentiment accuracy, condition differences, P50/P95 latency and RTF.

## A stronger benchmark plan

1. **IEMOCAP:** the common four-class academic comparison; a session/speaker-independent
   split should be used.
2. **MSP-Podcast / SERB:** a large, natural-speech benchmark. It requires an academic
   licence and especially excludes telephone-band recordings.
3. **Representative Turkish calls:** the mandatory final step of the production decision.
   It must be measured with the real codec, noise, channel ownership and a human-labelling
   protocol.

MSP-Podcast baseline and the continuous leaderboard:

- https://github.com/msplabresearch/MSP-Podcast_Challenge
- https://lab-msp.com/MSP-Podcast_Competition/SERB/

SenseVoice offers ASR+SER in the same toolkit, but its official language coverage does not include Turkish. When domain labels are available, Emotion2Vec- or WavLM-based fine-tuning is a more
meaningful next step than a zero-shot model change.
For a comprehensive literature review, dataset comparison, and verification benchmark protocols, see [docs/speech-emotion-recognition-review.md](../speech-emotion-recognition-review.md).

## Package boundary

`sa_emotion` builds only on `sa_core` and does not import another engine. Speech activity detection and speaker diarization are **optionally injected** collaborators: the service depends only at the
type level on the `VoiceActivityDetector` and `SpeakerDiarizer` interfaces, and when neither is provided it works with pure per-channel NumPy windowing. Choosing the concrete backends (`create_vad`,
`create_diarizer`) is the host layer's job:

```python
from sa_app.orchestration import create_emotion_service  # reads config, builds backends
from sa_emotion import EmotionAnalysisService  # engine, depends only on sa_core
```

`create_emotion_service` and `analyze_audio` therefore live in `sa_app.orchestration`, not in `sa_emotion`. `tests/unit/test_engine_import_isolation.py` verifies that `sa_emotion` can be imported with
torch, funasr, onnxruntime, sherpa-onnx and the web frameworks blocked.
