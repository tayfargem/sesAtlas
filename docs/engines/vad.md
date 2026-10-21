# Voice activity detection (VAD)

Status verified: 0.126.5 working tree (2026-10-21)

This document is the single place for how SesAtlas detects speech: what VAD decides, the `vad.provider` backends and the web benchmark data behind the default, the automatic robustness/retry policy,
and calibration advice. The audio pipeline that feeds VAD (format, transcoding, channel decision) lives in [audio.md](audio.md); how VAD's speech intervals are combined with diarization is in
[diarization.md](diarization.md).

## What VAD decides

Voice Activity Detection makes a **speech present/absent** decision on every mono stream and produces a list of `SpeechSegment(start_seconds, end_seconds)`. VAD does not say who is speaking or how
many people there are. It limits how much silence and long noise corrupt the embedding centroid and avoids unnecessary model computation.

## Selectable backends

`vad.provider` selects the backend and defaults to `firered`; the factory in `vad/__init__.py` routes each value.

| `vad.provider` | Backend | Status in SesAtlas |
|---|---|---|
| `firered` | FireRedVAD (default) | Real backend, ships a snapshot with a default install |
| `silero` | Silero VAD ONNX | Real backend |
| `ten` | TEN VAD | Real backend, model bundled inside the `ten-vad` wheel (no download); see licence caveat below |
| `pyannote` | pyannote.audio segmentation | Placeholder — raises `ModelUnavailableError` at use, not a real backend |
| `webrtc` | WebRTC VAD | Placeholder — raises `ModelUnavailableError` at use, not a real backend |
| `fake` | PassThroughVad | Deterministic weight-free backend for tests and demos |

The two placeholders are deliberate: they select the backend so the contract and the settings surface are in place, but the actual engine is not integrated yet, so choosing them raises an actionable
`ModelUnavailableError` pointing at the work that remains rather than silently misbehaving. See the `PlaceholderVoiceActivityDetector` in `sa_core/vad/placeholders.py`.

### Backend wiring and configuration effects

- `firered` (`vad/firered_vad.py`) loads the `fireredvad` package's non-streaming model from
  the pinned snapshot under `vad.model_dir` (default `models/fireredvad/VAD`; download it with
  `python scripts/download_models.py fireredvad`). It is a **16 kHz-only** backend: assembly
  rejects a non-16 kHz target rate when `firered` is selected, and the float stream is
  converted to int16 PCM for the model's Kaldi fbank. One model instance is lazily built per
  threshold so the retry ladder below can reuse it.
- `silero` (`vad/silero_vad.py`) loads the official `silero-vad` package with `onnx=True`.
  Because the pipeline has already converted the audio to 16 kHz, the sample rate the model
  expects is supplied; the official project supports 8 and 16 kHz.
- `ten` (`vad/ten_vad.py`) is a **16 kHz-only**, frame-level backend whose 256-sample hop is a
  16 ms frame. The `ten-vad` wheel bundles the model and its native runtime, so there is no
  snapshot to download, but the wheel's Linux build needs the system **libc++** runtime
  installed (e.g. `libc++`/`libc++-dev`). The backend thresholds each frame's returned speech
  probability itself, so the robustness retry ladder needs only one handler.

Configuration effects:

- `threshold` (default `0.5`): speech probability threshold. Raising it may reduce false
  positives, but quiet or noisy speech can be lost.
- `min_speech_duration_ms`: very short activations do not count as speech.
- `min_silence_duration_ms`: the silence required to separate adjacent speech chunks.
- `smooth_window_size` (firered only, default `5`): the smoothing window over frame posteriors.
- `enabled=false`: `PassThroughVad` accepts the whole stream as a single speech segment.

## Simplest decision

All five real/planned engines run on CPU — though `pyannote` only reaches its published speed on a GPU (see the benchmark table). FireRedVAD is the default because it is currently the strongest
published accuracy-to-cost ratio on a multilingual benchmark and is the fastest of the
neural options:

- **Highest published F1** on the 102-language FLEURS-VAD-102 benchmark (97.57% F1,
  99.60% AUC-ROC), ahead of Silero (95.95%), TEN-VAD, FunASR-VAD and WebRTC (52.30%).
- **Small model** (~0.6 M parameters) and a low real-time factor, so it stays practical on
  the same CPU paths the other engines already use.
- **Multilingual** out of the box (speech/singing/music detection in 100+ languages) — the
  corpus is Turkish telephone/contact-centre audio, but the VAD decision itself needs no
  Turkish-specific data.

Use Silero when you already depend on its 8/16 kHz behaviour and want a lighter dependency, or when you want the same architecture the project used before FireRedVAD. Use `ten` when you want a very
lightweight, no-download low-latency VAD and the TEN licensing conditions are acceptable for your deployment (see the provider table below). Revisit `pyannote`/`webrtc` only if the trade-offs in the
table below are what you need, and note that neither is wired up yet.

## Provider by provider

| Provider | Brief | Advantages | Disadvantages / when to choose another |
|---|---|---|---|
| **FireRedVAD** (`firered`) | DFSMN-based, ~0.6 M params; non-streaming + streaming VAD and audio-event detection in 100+ languages; `fireredvad[cpu]` extra. | Top published F1/AUC on FLEURS-VAD-102; very low false-alarm (2.69%); fast (low RTF) and small; multilingual. | Newer, fewer independent long-term audits; 16 kHz only; adds a Hugging Face snapshot to the default install. Choose when you want the strongest measured accuracy for the CPU cost. |
| **Silero VAD** (`silero`) | Well-established ONNX model (~0.3 M params); the engine SesAtlas shipped before FireRedVAD. | Mature, widely deployed, lightweight, supports streaming 32 ms chunks and 8/16 kHz; strong domain ROC-AUC (v5/v6 lead on the Silero multi-domain table). | Slightly below FireRedVAD on FLEURS-VAD-102 F1 and miss-rate; higher false-alarm than FireRed (9.41% there). Choose for maturity and broad ecosystem support. |
| **TEN VAD** (`ten`) | Tiny (≈324 KB onnx) ultra-low-latency VAD by Agora; 16 ms frames inside a `ten-vad` wheel (no download). | Very lightweight and low-latency; competitive FLEURS F1 (95.19%) at a low RTF; no model asset to fetch on disk. | **"Apache-2.0 with additional conditions" licence**: restricts competing with Agora, redistributing derivatives, and hosting on end-user devices — source-available but not fully permissive, so it is opt-in only, not the default. Needs the system libc++ runtime on Linux. |
| **pyannote.audio** (`pyannote`) | Segmentation model (~1.5 M params) used for voice/speaker activity, tuned with speech-change detection; close to the diarization ecosystem. | Highest F1 on noisy third-party VoxConverse runs; near-zero miss rate in some reports; a single model powering VAD and diarization. | Not designed for streaming/realtime by default; historically expected a GPU and was slow on short clips; **gated Hugging Face model** (agree to a licence) and a heavier dependency; high false-alarm (≈50% FAR on a noisy third-party set) means it over-predicts speech. Choose on GPU-backed, offline, non-streaming pipelines that already use pyannote for diarization. |
| **WebRTC VAD** (`webrtc`) | Classic lightweight, pitch/dithering-based VAD, originally for realtime telephony. | Extremely fast and tiny; practical for telephone audio; no model download. | Poor speech/noise separation on music or noisy audio; fixed frame rules and aggressiveness levels; very low F1 (52.30% on FLEURS-VAD-102) and high miss rate. Choose only for constrained realtime telephony-style flows. |

## Automatic VAD robustness

The default `vad.robustness` policy inspects the audio level before VAD, on a copy used only for the decision. Peak, total RMS, the 95th percentile of 20 ms frame RMS and the clipping ratio are
measured. When the frame level is below `-23 dBFS`, at most `+20 dB` of gain is applied; the result is bounded by the `-1 dBFS` ceiling. This ceiling caps the boosted **decision copy** only: the
stream that reaches the embedder is not modified.

If the first call returns nothing and the recording is not silent, the selected backend is retried at the `0.40` and `0.30` thresholds in that order. This is not a VAD bypass: the recording must still
satisfy the minimum speech duration condition. No retry happens for real silence below `-60 dBFS` frame level.

Empty results are returned in the 422 response under `diagnostics` with peak/RMS, clipping, applied gain, the thresholds tried, the attempt count, the segment count and a reason code; the same
information is logged with the request id.

## Calibration advice

The VAD threshold is independent of the speaker-recognition threshold. On clean studio, telephone, far-microphone and noisy sets, measure separately:

- how many seconds of real speech are lost
- how much non-speech is accepted
- the net effect on the embedding/identification result
- the real-time factor and CPU cost

## Web benchmark results

The numbers below are **third-party published results, not SesAtlas measurements**. They are the reason FireRedVAD is the default, but treat them as indicative: metrics depend on the dataset, the
operating threshold and the hardware. SesAtlas has not run its own benchmark of these engines on Turkish call audio yet (see `docs/plans/TODO.md`).

### FLEURS-VAD-102 (FireRed paper, frame level, fixed threshold 0.5)

Frame-level figures on 9,443 files across 102 languages with 25 ms windows and 10 ms shift. Source: [FireRedASR2S paper §7.2](https://arxiv.org/abs/2603.10420) and the [FireRedVAD
repository](https://github.com/FireRedTeam/FireRedVAD). Pyannote is not in this table (it either was not evaluated or does not expose a comparable fixed-threshold VAD decision).

| Metric | FireRedVAD | Silero | TEN-VAD | FunASR-VAD | WebRTC |
|---|---|---|---|---|---|
| AUC-ROC ↑ | **99.60** | 97.99 | 97.81 | – | – |
| F1 ↑ | **97.57** | 95.95 | 95.19 | 90.91 | 52.30 |
| False-alarm rate ↓ | **2.69** | 9.41 | 15.47 | 44.03 | 2.83 |
| Miss rate ↓ | 3.62 | 3.95 | 2.95 | **0.42** | 64.15 |

FunASR-VAD buys a low miss rate at the cost of a very high false-alarm rate (44.03%), i.e. it over-predicts speech. FireRedVAD and Silero are the balanced operating points; WebRTC has a tiny footprint
but a miss rate that makes it unsuitable as a general VAD.

### Silero quality metrics (ROC-AUC, 31.25 ms segments, multi-domain)

Averages across Silero's multi-domain validation sets (AliMeeting, Earnings-21, MSDWild, AISHELL-4, VoxConverse, LibriParty, private speech). Source: the [Silero VAD quality-metrics
wiki](https://github.com/snakers4/silero-vad/wiki/Quality-Metrics). This table includes WebRTC and the FireRed family but not pyannote; it is a useful cross-domain check that complements the
single-dataset FLEURS table.

| Model | Multi-domain ROC-AUC avg |
|---|---|
| Silero v6 | **0.97** |
| Silero v5 | 0.96 |
| FireRed VAD (non-streaming) | 0.94 |
| FireRed Streaming VAD | 0.93 |
| TEN-VAD | 0.93 |
| WebRTC | 0.73 |

Silero v5/v6 edge FireRedVAD on these predominantly clean speech/silence domains, while the FLEURS-VAD-102 table has FireRedVAD ahead. Both are close; the choice between the two is a threshold/dataset
effect more than a clear quality gap.

### Third-party efficiency and noisy-conversation set (VoxConverse)

Independent runs on the VoxConverse test set (multi-speaker conversation, 10 ms resolution) on an Apple M2 Max. Source: the [speech-swift VAD
benchmark](https://github.com/soniqo/speech-swift/blob/main/docs/benchmarks/vad-detection.md). This is the set that shows pyannote's behaviour on noisy, non-speech-heavy audio and gives representative
RTF values.

| Engine | Params | Backend | F1 % | FAR % | Miss % | RTF | Cold start |
|---|---|---|---|---|---|---|---|
| Pyannote | 1.5 M | MLX (GPU) | 98.22 | 50.09 | 0.19 | 0.358 | ~2 s |
| Silero v5 | 309 K | CoreML (ANE) | 97.52 | 33.29 | 2.69 | 0.022 | ~1 s |
| Silero v5 | 309 K | MLX (GPU) | 95.98 | 21.02 | 5.88 | 0.027 | ~1 s |
| FireRedVAD | 588 K | CoreML (ANE) | 94.21 | 40.12 | 5.05 | 0.007 | ~0.5 s |

Reading this table:

- **Pyannote** is the most accurate (98.22% F1, ~0% miss) but at roughly **50% false
  alarm** on noise-heavy multi-speaker audio and it needed a GPU here (RTF 0.358). For a
  real-time call screen this over-prediction would waste downstream ASR compute.
- **Silero** balances F1 (~96–97%) with lower false-alarm and a streaming chunk size.
- **FireRedVAD** is the fastest (RTF 0.007, ≈135× real-time) with a much lower published
  false-alarm on FLEURS. Its lower VoxConverse F1 versus the paper is reported as a
  dataset effect (verified by the authors against exact Kaldi features), not an
  implementation error.

## Tracked alternatives (not selectable)

Reviewed against the [Awesome-VAD](https://github.com/bigcash/awesome-vad) list plus other ideas. These are tracked for future consideration, **not** selectable `vad.provider` values today — adding
one means implementing a real backend behind the existing VAD interface (and, when the weights are not bundled with the package, a model downloader). Licensing and runtime fit are the main gate, which
is why none here is wired up yet:

| Alternative | What it is | Why consider it | Gate / caveat |
|---|---|---|---|
| **Brouhaha** (`marianne-m/brouhaha-vad`, 2023) | SpeechBrain multi-task model predicting VAD **plus** SNR and C50 reverberation from one pass. MIT licensed. | Robust to the call-center background noise our Turkish audio has; matches the existing `speechbrain` dependency; the extra SNR/C50 outputs are free diagnostics. | Segment-based (whole 10 s files), not streaming; pulls in more of the SpeechBrain/pyannote surface than the current ONNX paths. |
| **FSMN VAD** (`iic/speech_fsmn_vad_zh-cn-16k-common`) | Deep-FSMN VAD from Alibaba DAMO, same neural family as FireRedVAD; integrated with FunASR/ModelScope, which SesAtlas already depends on. | Natural ASR-integrated option if FunASR becomes the ASR path; streaming variant available; ONNX export exists. | Licensing is model-card dependent: the ONNX export is marked Apache-2.0, but the PyTorch/FunASR path uses Alibaba's Model License Agreement. Corpus is mostly SIL-derived Chinese; needs Turkish/noise calibration. |
| **Picovoice Cobra** | Commercial on-device VAD (Picovoice V2-quality). | Polished on-device behavior on constrained hardware. | Proprietary/commercial with a limited free tier; conflicts with SesAtlas's open, self-hosted model philosophy, so low priority. |
| NVIDIA **MarbleNet** | Small 1D separable-convolution VAD, compatible with NeMo diarization. | Strong publication record in the NeMo ecosystem. | The NeMo dependency may be too heavy for this CPU PoC. |
| Energy/RMS threshold | Simple level-based speech/noise split. | Dependency-free and explainable. | Fragile when noise changes; for production only in a controlled environment. |

Also in the Awesome-VAD list but deliberately **not** tracked: older/academic projects (VADNet, CNN-VAD, GPV), small single-maintainer tools (jtkim, techlord-rnd), and signal-processing helpers that
are not speech-specific (auditok, athena-signal) — no accuracy or ecosystem reason to prefer them over the options above.

If we later add another real engine, the strongest contenders are **Brouhaha** (noise robustness, reuses the SpeechBrain dependency we already have) and **FSMN VAD** (ASR integration, same family as
FireRed) — both only after their streaming and licensing-fit questions are resolved.

## Sources

- [FireRedVAD repository](https://github.com/FireRedTeam/FireRedVAD) — FLEURS-VAD-102 table.
- [FireRedASR2S paper](https://arxiv.org/abs/2603.10420) — VAD evaluation §7.2.
- [Silero VAD quality-metrics wiki](https://github.com/snakers4/silero-vad/wiki/Quality-Metrics) — multi-domain ROC-AUC.
- [speech-swift VAD benchmark](https://github.com/soniqo/speech-swift/blob/main/docs/benchmarks/vad-detection.md) — VoxConverse numbers and RTF.
- [pyannote.audio](https://github.com/pyannote/pyannote-audio) — the segmentation model this document only plans to use.
- [Awesome-VAD](https://github.com/bigcash/awesome-vad) — the VAD list behind the tracked alternatives section.
- [Silero VAD official repository](https://github.com/snakers4/silero-vad) — the real `silero` backend.
- [TEN VAD](https://theten.ai/docs/ten_vad) and its [source repository](https://github.com/TEN-framework/ten-vad) — the real `ten` backend and its licensing conditions.
- [NVIDIA NeMo](https://docs.nvidia.com/nemo/speech/nightly/asr/speech_classification/models.html) — MarbleNet model documentation.
- [pyannote.audio paper](https://arxiv.org/abs/1911.01255) — the segmentation approach the `pyannote` placeholder and diarization rely on.
