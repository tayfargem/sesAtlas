# SesAtlas Optimization & Pipeline Design Log

Cross-session optimization log maintained by the review plan. Tracks profiling observations, hardware utilization bottlenecks, algorithmic redundancies, and prioritized pipeline proposals.

---

## 1. Hardware Utilization Audit

### 1.1 GPU Bottlenecks (CUDA Path)
- **Zero Batching Across Windowed Embeddings (Low SM Occupancy):**
  In `sa_speaker/embedding/windowing.py` and concrete embedders (`campplus.py`, `redimnet2.py`, `ecapa.py`),
  `embedding_windows` extracts $N$ windows ($1.5\text{s}$ at $16\text{kHz} = 24{,}000$ float32 samples).
  Instead of evaluating an $[N, 24000]$ batch in a single forward pass, `SpeakerEmbedder.embed()` is
  invoked in a Python `for` loop. For a 30s utterance ($N \approx 20$), this launches 20 separate single-sample
  kernels, keeping GPU Streaming Multiprocessor (SM) occupancy $< 15\%$ and spending most GPU time in
  kernel launch overhead rather than tensor computations.
- **Synchronous H2D and D2H Copies Without Pinned Memory:**
  `RedimNet2Embedder.embed` calls `.to(self.device)` and `.cpu().numpy()` synchronously on each window.
  Host memory is unpinned (standard pageable RAM), preventing DMA transfer overlap and causing CPU-GPU
  synchronization barriers on every window slice.
- **Absence of CUDA Streams:**
  Inference is executed strictly on the default (legacy) CUDA stream (`stream 0`). Independent operations
  (e.g., VAD on chunk $k+1$ and model inference on chunk $k$, or concurrent speaker embedding and SER inference)
  cannot overlap compute and memory transfers.

### 1.2 CPU Bottlenecks (Host & GIL)
- **Python GIL Contention in Streaming & Background Workers:**
  `/v1/stream` uses an in-process threadpool to run emotion analysis alongside async WebSocket polling.
  Both compute-intensive NumPy calculations and PyTorch tensor operations hold the GIL during preprocessing
  and window slicing, introducing jitter and latency spikes in WebSocket frame acknowledgments.
- **Repeated Single-Threaded Audio Resampling:**
  `scipy.signal.resample_poly` is executed on CPU for every audio file loaded. On long audio or multi-channel
  telephony streams, polyphase FIR filtering is executed sequentially on a single thread.

---

## 2. Algorithmic Review

### 2.1 Audio Resampling & Preprocessing
- **Current:** `scipy.signal.resample_poly` with GCD ratio calculation.
- **Assessment:** High numerical accuracy (FIR polyphase filter), but computationally expensive on CPU.
- **Optimization:** For 8 kHz $\to$ 16 kHz telephony upsampling (the dominant use case in SesAtlas),
  the resampling ratio is exactly $2\times$ ($L=2, M=1$). An optimized 2x interpolation filter or fast polyphase
  kernel (or `soxr` / `torchaudio.functional.resample` using Libsoxr) runs $4\times - 8\times$ faster.

### 2.2 Voice Activity Detection (VAD)
- **Current:** Silero VAD (ONNX runtime) invoked via `get_speech_timestamps`.
- **Assessment:** High accuracy on conversational and noisy speech.
- **Bottleneck:** When `robustness.enabled` triggers a retry threshold because the default threshold returned no speech,
  `SileroVoiceActivityDetector._timestamps` re-runs the entire ONNX model on all 512-sample frames from scratch.
  Caching chunk speech probabilities on the first pass would make retry evaluation virtually instantaneous ($< 1\text{ms}$).

### 2.3 Diarization & Clustering
- **Current:** Sherpa-ONNX offline diarization (`pyannote-segmentation-3.0` + `3dspeaker-eres2net-base`).
- **Bottleneck:** When detected speaker count falls outside `[min_speakers, max_speakers]`, `SherpaOnnxDiarizer.diarize`
  re-executes `self._process(audio, ...)` completely. This re-runs Pyannote segmentation and ERes2Net embedding extraction
  on the full audio, even though only clustering parameters need updating.

### 2.4 Vector Search & Metric Matching
- **Current:** `SimhashCoder` converts float embeddings to 256-bit binary codes. Hamming distances are computed via
  `np.bitwise_xor` followed by `np.unpackbits(..., axis=2).sum(axis=2)`.
- **Bottleneck:** `np.unpackbits` expands 32 bytes of packed bits into 256 bytes of uint8s per comparison, creating an
  $8\times$ memory footprint expansion and significant memory bandwidth pressure.
  In addition, `_candidate_speakers` recomputes Simhash codes for all database references on every search call instead
  of precomputing them once during catalog build.

---

## 3. Redundancy Detection

| # | Redundancy Description | Location | Impact |
|---|------------------------|----------|--------|
| **R1** | **Duplicate Audio I/O & Preprocessing in `/v1/process`:** The file is read from disk and preprocessed twice (once by `SpeakerEngine.process` and once by `EmotionAnalysisService.analyze_audio`). | `api/inference_worker.py:78-80` | Double disk read & redundant polyphase resampling. |
| **R2** | **Duplicate VAD & Diarization in `/v1/process`:** Silero VAD and Sherpa-ONNX Diarization are executed twice on identical audio (once in speaker identification, then repeated in emotion analysis). | `sa_emotion/service.py:131-137` | $2\times$ execution of the heaviest neural models in the pipeline. |
| **R3** | **Unbatched Window Inference:** Embedders (`campplus`, `redimnet2`, `ecapa`) and SER (`emotion2vec`) evaluate $N$ overlapping windows one-by-one in serial Python loops. | `sa_speaker/embedding/windowing.py:60`, `sa_emotion/service.py:176` | $15\times - 30\times$ kernel launch overhead; GPU SM underutilization. |
| **R4** | **Disk Round-Trip on Streaming Telephony Windows:** `TelephonyLiveStreamHandler` writes raw PCM frames to temporary `.wav` files on disk for every 1-3s window, which are immediately re-read by the analyzer. | `sa_app/streaming/live_stream.py:80-93` | High filesystem I/O, disk wear, OS file locking latency. |
| **R5** | **On-the-fly Reference Simhash Calculation:** Searching against the NumPy catalog re-hashes all enrolled reference embeddings on every search query. | `sa_speaker/search/numpy_search.py:53-64` | Repeated redundant matrix multiplication & Simhash projection. |
| **R6** | **Eager Model Instantiation at Worker Boot:** `create_services` instantiates VAD, Diarizer, Embedder, STT, and SER engines at worker startup even when serving single-purpose requests. | `sa_app/orchestration/services.py:46-50` | 25s–66s worker boot & recycling delay. |

---

## 4. Prioritized Optimization Proposals

### Proposal 1: Unified Single-Pass Pipeline Architecture
- **Concept:** Pass pre-computed VAD segments, diarization tracks, and preprocessed audio streams directly from `SpeakerEngine` into `EmotionAnalysisService` (and optional STT) during `/v1/process`.
- **Expected Impact:**
  - Eliminates 100% of duplicate VAD and Diarization runs.
  - Reduces total `/v1/process` latency by **35% – 50%**.

### Proposal 2: Native Batched Inference (`embed_batch` & `predict_batch`)
- **Concept:** Stack windowed audio slices into contiguous $[B, T]$ tensors and evaluate them in a single batched forward pass in `CampPlusEmbedder`, `RedimNet2Embedder`, `EcapaEmbedder`, and `Emotion2VecEmotionAnalyzer`.
- **Expected Impact:**
  - GPU compute speedup of **$2.5\times - 4\times$** on embedding extraction.
  - SM occupancy increase from $\sim 15\%$ to $> 70\%$.

### Proposal 3: Zero-Disk In-Memory Streaming Pipeline
- **Concept:** Update `TelephonyLiveStreamHandler` and `EmotionAnalysisService` to accept in-memory `AudioStream` objects (`np.ndarray` slices) directly without writing temporary `.wav` files to disk.
- **Expected Impact:**
  - Streaming window processing latency reduced by **$15\text{ms} - 30\text{ms}$** per frame.
  - Zero filesystem I/O and zero temporary file cleanup risks.

### Proposal 4: Catalog Simhash Precomputation & Vectorized Popcount
- **Concept:** Precompute Simhash codes for all speaker references during catalog indexing/rebuilding. Replace `np.unpackbits` with lookup-table bit popcount or 64-bit integer bit twiddling.
- **Expected Impact:**
  - $8\times$ reduction in peak memory usage during candidate retrieval.
  - Retrieval time reduced by **$60\% - 75\%$** on catalogs $> 1{,}000$ speakers.

### Proposal 5: Lazy Model Loading in Inference Workers
- **Concept:** Load STT and SER models on first invocation rather than eagerly at worker boot.
- **Expected Impact:**
  - Worker spawn and recycling time reduced from $\sim 25\text{s}$ to $< 2\text{s}$ for speaker-only operations.

---

## 5. Implemented Optimizations Status (Session 3)

| Proposal | Implementation Summary | Status |
|----------|------------------------|--------|
| **Proposal 1: Unified Single-Pass Pipeline Architecture** | Added `SpeakerEngine.process_with_tracks()` to return diarized tracks alongside `ProcessingResult`. Updated `EmotionAnalysisService.analyze_audio()` to accept `precomputed_tracks` and `sample_rate`. Modified `inference_worker.py` to route diarized tracks into emotion analysis, eliminating duplicate audio I/O, VAD detection, and Sherpa-ONNX diarization passes. | **COMPLETED & VERIFIED** |
| **Proposal 2: Native Batched Inference** | Implemented `embed_batch()` in `RedimNet2Embedder`, `EcapaEmbedder`, and `CampPlusEmbedder` to process stacked $[B, T]$ batches in a single forward model pass instead of Python sequential loops. | **COMPLETED & VERIFIED** |
| **Proposal 3: Zero-Disk In-Memory Streaming Pipeline** | Added `window_audio()` in `TelephonyLiveStreamHandler` to directly construct `AudioData` from raw PCM16LE stream frames. Enhanced `EmotionAnalysisService.analyze_audio()` to process `AudioData` in memory. Updated WebSocket `emotion_worker()` in `analysis.py` to eliminate all temporary WAV file creation and unlinking. | **COMPLETED & VERIFIED** |
| **Proposal 4: Catalog Simhash Precomputation & Popcount LUT** | Implemented `_POPCOUNT_8` uint8 lookup table in `metric_scores()` to replace memory-heavy `np.unpackbits()` ($8\times$ memory reduction). Precomputed and cached binary codes (`_reference_codes`, `_profile_codes`, `_sub_center_codes`) during `NumPySearchBackend.rebuild()` and reused during candidate scoring. | **COMPLETED & VERIFIED** |
| **Proposal 5: Lazy Model Loading in Inference Workers** | The three STT engines (Faster-Whisper, Wav2Vec2, noisy Whisper) and the Antalia-2 Mini TTS engine construct without loading their backends and load the model on the first `transcribe`/`synthesize` under a lock, matching the already-lazy embedders, Silero VAD, Sherpa diarizer and emotion2vec analyzer. Worker spawn and recycling no longer pay for engines the traffic never uses; an unavailable backend surfaces the actionable `ModelUnavailableError` on first use instead of at boot. | **COMPLETED & VERIFIED** |

