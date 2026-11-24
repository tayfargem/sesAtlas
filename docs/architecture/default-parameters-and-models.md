# Default Parameters and Models Reference

Status verified: 0.129.0 working tree (2026-11-24)

This document provides a single consolidated reference for all default configuration parameters and machine learning models across SesAtlas engines and application layers.

The configuration hierarchy is rooted in `config/base.yaml`, mapped through typed Pydantic schemas in `src/sa_core/config/models.py`, `src/sa_speaker/config.py`, `src/sa_emotion/config.py`, `src/sa_stt/config.py`, `src/sa_tts/config.py`, and assembled into `ApplicationConfig` in `src/sa_app/config/assembly.py`.

---

## 1. Machine Learning Models Summary

The table below summarizes every ML model supported in SesAtlas, including capability area, provider name, model identifier, default pinned revision or download artifact, and operational characteristics.

| Capability / Engine | Config Provider (`provider`) | Model Identifier (`model`) | Source & Repository | Pinned Revision / Main Asset | Dimensions / Sample Rate | Purpose & Notes |
|---|---|---|---|---|---|---|
| **Voice Activity Detection (VAD)** | `firered` *(default)* | FireRedVAD Non-Streaming | HuggingFace: `FireRedTeam/FireRedVAD` | `7990aaccc6b7aec1e527743bd30201f2c4a03b8c` (`cmvn.ark`, `model.pth.tar`) | 16 kHz | Speech boundary extraction; default backend. Model directory `models/fireredvad/VAD`. |
| **VAD (Alternative)** | `silero` | Silero VAD (v4/v5) | TorchHub / ONNX | Official release tag | 8 kHz or 16 kHz | Lightweight VAD alternative. |
| **VAD (Alternative)** | `ten` | TEN VAD | ONNX Runtime | Official release asset | 16 kHz | Ultra-low-latency ONNX VAD. |
| **Speaker Diarization** | `sherpa_onnx` *(default)* | PyAnnote 3.0 Segmentation + 3D-Speaker | GitHub: `k2-fsa/sherpa-onnx` release assets | `official-release-assets` (`model.onnx`, `3dspeaker-eres2net-base.onnx`) | 16 kHz | Multi-speaker segmentation and clustering ("who spoke when"). Disabled by default (`diarization.enabled: false`). |
| **Speaker Embedding** | `campplus` *(default)* | `campplus_cn_common` (variant `3dspeaker_16k`) | ModelScope / HF: `iic/speech_campplus_sv_zh-cn_16k-common` | `a045b2afcaa9c3049c98a9215a2bc274407ab237` (`campplus_cn_common.bin`) | 512-dim, 16 kHz | Dense acoustic voiceprint extraction; default speaker recognition model. |
| **Speaker Embedding (Alternative)** | `redimnet2` | `b2` (`redimnet2_b2`) | GitHub: `PalabraAI/redimnet2` | `cdc875670034dd7068013ca2ab21ec083a040ff8` (`b2-vox2-lm.pt`) | 192-dim, 16 kHz | High-speed, lightweight speaker embedding backend. |
| **Speaker Embedding (Alternative)** | `ecapa` | `speechbrain_voxceleb` (`ecapa_speechbrain_voxceleb`) | HuggingFace: `speechbrain/spkrec-ecapa-voxceleb` | `0f99f2d0ebe89ac095bcc5903c4dd8f72b367286` (`embedding_model.ckpt`) | 192-dim, 16 kHz | Standard ECAPA-TDNN baseline model. |
| **Speech Emotion Recognition (SER)** | `emotion2vec` *(default)* | `emotion2vec_plus_base` | HuggingFace / ModelScope: `emotion2vec/emotion2vec_plus_base` | `ff826f296ee8d43eccf03f955defdde668c21648` | 16 kHz | 9-class perceived acoustic emotion classification (Angry, Disgusted, Fearful, Happy, Neutral, Other, Sad, Surprised, Unknown). |
| **SER (Alternative)** | `emotion2vec` | `emotion2vec_plus_large` | HuggingFace / ModelScope: `emotion2vec/emotion2vec_plus_large` | `6b7a78bba3268a48d87d3d8ebb99f68a93c41d6b` | 16 kHz | Larger parameter variant of Emotion2Vec+. |
| **Speech-to-Text (STT)** | `faster_whisper` *(default)* | `ogulcanakca/faster-whisper-small-tr` | HuggingFace: `ogulcanakca/faster-whisper-small-tr` | CTranslate2 snapshot | 16 kHz | Fast Turkish speech-to-text with `int8` quantization and beam size 5. |
| **STT (Alternative)** | `wav2vec2` | Turkish wav2vec2 CTC | HuggingFace | Model checkpoint | 16 kHz | CTC-based Turkish ASR model. |
| **Text-to-Speech (TTS)** | `antalia_mini` *(default)* | `cloud0day3/antalia-mini` (Antalia-2 Mini) | HuggingFace: `cloud0day3/antalia-mini` | `8a79528770af2ed5cb6d3b9ac1248d370429f272` | 48 kHz (native, fp32) | High-fidelity Turkish text-to-speech engine using 8 flow-matching steps. |

---

## 2. Default Configuration Parameters (`config/base.yaml`)

### 2.1 Core Application & Paths (`app`, `paths`)

| Section | Parameter | Default Value | Type | Description |
|---|---|---|---|---|
| `app` | `mode` | `identify` | `string` | Inert legacy key kept for schema backward compatibility. |
| `app` | `device` | `auto` | `string` | Hardware accelerator preference: `"auto"`, `"cpu"`, or `"cuda"`. |
| `paths` | `database` | `data/database/speakers.db` | `Path` | SQLite database storing speaker metadata and reference records. |
| `paths` | `index` | `data/indexes/speakers.faiss` | `Path` | FAISS vector index file storing reference/centroid embeddings. |
| `paths` | `models` | `models` | `Path` | Base directory for downloaded offline model checkpoints. |
| `paths` | `enrollment` | `data/enrollment` | `Path` | Directory for enrollment temporary and cached files. |
| `paths` | `calibration` | `data/calibration/matching.json` | `Path` | Path to score calibration parameters artifact. |
| `paths` | `data_sources` | `data/data-sources.db` | `Path` | SQLite database registering filesystem folders as data sources. |
| `paths` | `decision_audit` | `data/audit/decisions.jsonl` | `Path` | Append-only JSONL log auditing identification decisions. |
| `paths` | `imports` | `data/imports` | `Path` | Staging area for browser-uploaded or URL-imported audio files. |
| `paths` | `reports` | `reports` | `Path` | Output directory for benchmark history and operational reports. |

### 2.2 Audio Processing & Ingestion (`audio`)

| Parameter | Default Value | Type | Description |
|---|---|---|---|
| `target_sample_rate` | `16000` | `int` | Uniform pipeline sample rate in Hz. Resampling occurs during load. |
| `channel_mode` | `auto` | `string` | Stereo handling: `"auto"` (per-file decision), `"mono"`, or `"split_channels"`. |
| `prefer_channel_separation` | `true` | `bool` | Whether multi-channel audio separates speakers per channel when possible. |
| `max_duration_seconds` | `300` | `float` | Maximum file duration (5 minutes) permitted for enrollment/analysis. |
| `over_duration_policy` | `reject` | `string` | Policy when duration exceeds maximum: `"reject"` or `"truncate"`. |
| `analysis_window_origin` | `full` | `string` | Audio window slice to inspect: `"full"`, `"head"`, or `"tail"`. |
| `analysis_window_seconds` | `null` | `float | null` | Window duration in seconds; `null` processes the full audio. |
| `mono_merge` | `mean` | `string` | Downmix algorithm for stereo to mono: `"mean"` or `"energy_select"`. |
| `merge_window_seconds` | `1.0` | `float` | Window size for `"energy_select"` mono merging. |
| `transcoder` | `sndfile` | `string` | Decoder: `"sndfile"` (WAV, FLAC, OGG, MP3) or `"ffmpeg"` (M4A/AAC, WebM). |
| `min_file_duration_seconds` | `60.0` | `float` | Minimum file duration threshold in seconds before processing. |
| `min_file_size_bytes` | `3145728` | `int` | Minimum file size threshold in bytes (3 MiB) for base profile. |
| `skip_policy` | `skip` | `string` | Action when file does not meet duration/size gates: `"skip"` or `"error"`. |

### 2.3 Voice Activity Detection (`vad`)

| Parameter | Default Value | Type | Description |
|---|---|---|---|
| `enabled` | `true` | `bool` | Master toggle for voice activity detection. |
| `provider` | `firered` | `string` | Active backend: `"firered"`, `"silero"`, `"ten"`, or `"fake"`. |
| `threshold` | `0.5` | `float` | Speech confidence decision threshold (0.0 to 1.0). |
| `min_speech_duration_ms` | `250` | `int` | Minimum continuous duration (ms) to count as a speech interval. |
| `min_silence_duration_ms` | `100` | `int` | Minimum silence gap (ms) to separate distinct speech intervals. |
| `model_dir` | `models/fireredvad/VAD` | `Path` | Directory holding non-streaming FireRedVAD weights. |
| `smooth_window_size` | `5` | `int` | Post-processing smoothing window in 10 ms frames. |
| `robustness.enabled` | `true` | `bool` | Dynamic gain normalization and multi-pass VAD retry. |
| `robustness.target_frame_rms_dbfs` | `-23.0` | `float` | Target RMS level in dBFS for input audio normalization. |
| `robustness.max_gain_db` | `20.0` | `float` | Maximum amplification gain allowed during normalization. |
| `robustness.peak_ceiling_dbfs` | `-1.0` | `float` | Peak ceiling in dBFS to prevent clipping distortion. |
| `robustness.frame_duration_ms` | `20` | `int` | Frame size in milliseconds for RMS energy calculation. |
| `robustness.frame_percentile` | `95.0` | `float` | Percentile used for RMS estimation across frames. |
| `robustness.silence_threshold_dbfs` | `-60.0` | `float` | Noise floor ceiling below which audio is treated as silent. |
| `robustness.retry_thresholds` | `[0.40, 0.30]` | `list[float]` | Fallback thresholds if initial pass finds zero speech. |

### 2.4 Diarization (`diarization`)

| Parameter | Default Value | Type | Description |
|---|---|---|---|
| `enabled` | `false` | `bool` | Master switch for multi-speaker diarization (off by default in base). |
| `provider` | `sherpa_onnx` | `string` | Diarization backend: `"sherpa_onnx"`, `"pyannote"`, `"nemo"`, or `"fake"`. |
| `expected_speakers` | `null` | `int | null` | Fixed speaker count; overrides `min_speakers`/`max_speakers` when set. |
| `min_speakers` | `1` | `int` | Minimum expected speaker count for clustering. |
| `max_speakers` | `4` | `int` | Maximum expected speaker count for clustering. |
| `overlap_detection` | `false` | `bool` | Whether overlapped speech detection is activated. |
| `clustering_threshold` | `0.5` | `float` | Distance threshold for clustering speech segments. |
| `min_duration_on` | `0.3` | `float` | Minimum active speech segment duration in seconds. |
| `min_duration_off` | `0.5` | `float` | Minimum silence duration between distinct speaker turns. |
| `min_cluster_duration` | `0.5` | `float` | Minimum cumulative speech duration required to retain a speaker cluster. |
| `max_stream_seconds` | `0` | `float` | Maximum stream duration before falling back to VAD-only (0 = unlimited). |
| `model` | `null` | `string | null` | Model ID or path (defaults to `"pyannote/speaker-diarization-3.1"` for pyannote, `"diar_msdd_telephonic"` for nemo). |
| `hf_token` | `null` | `string | null` | Optional Hugging Face token for accessing gated pyannote models. |

### 2.5 Speaker Embeddings (`embedding`)

| Parameter | Default Value | Type | Description |
|---|---|---|---|
| `provider` | `campplus` | `string` | Embedding provider: `"campplus"`, `"redimnet2"`, `"ecapa"`, or `"fake"`. |
| `model` | `campplus_cn_common` | `string` | Model variant/folder name (resolves to `3dspeaker_16k`). |
| `device` | `auto` | `string` | Device for embedding inference: `"auto"`, `"cpu"`, or `"cuda"`. |
| `batch_size` | `32` | `int` | GPU batch size for length-bucketed segment extraction. |
| `min_segment_seconds` | `1.0` | `float` | Minimum segment length needed to extract an embedding. |
| `segment_aggregation` | `duration_weighted_centroid` | `string` | Segment combination: `"centroid"` or `"duration_weighted_centroid"`. |
| `window_seconds` | `3.0` | `float` | Sliding window length in seconds for long speech chunks. |
| `window_hop_seconds` | `1.5` | `float` | Hop step between consecutive sliding windows. |
| `max_query_windows` | `6` | `int` | Maximum query sub-windows extracted from query speech. |

### 2.6 Speech Emotion Recognition (`emotion`)

| Parameter | Default Value | Type | Description |
|---|---|---|---|
| `enabled` | `true` | `bool` | Master switch for emotion analysis during processing. |
| `provider` | `emotion2vec` | `string` | Backend: `"emotion2vec"` or `"fake"`. |
| `model` | `emotion2vec_plus_base` | `string` | Model checkpoint: `"emotion2vec_plus_base"` or `"emotion2vec_plus_large"`. |
| `device` | `auto` | `string` | Compute device: `"auto"`, `"cpu"`, or `"cuda"`. |
| `window_seconds` | `10.0` | `float` | Window size in seconds for sliding acoustic emotion evaluation. |
| `hop_seconds` | `5.0` | `float` | Step stride in seconds between consecutive emotion analysis windows. |
| `min_speech_seconds` | `1.0` | `float` | Minimum active speech required in a window to emit emotion predictions. |
| `confidence_threshold` | `0.0` | `float` | Minimum class probability threshold (0.0 to 1.0) to register emotion. |

### 2.7 Speech to Text (`stt`)

| Parameter | Default Value | Type | Description |
|---|---|---|---|
| `enabled` | `true` | `bool` | Master switch for automatic speech transcription. |
| `provider` | `faster_whisper` | `string` | Backend: `"faster_whisper"`, `"wav2vec2"`, or `"noisy_whisper"`. |
| `model` | `ogulcanakca/faster-whisper-small-tr` | `string` | HuggingFace CTranslate2 model identifier. |
| `device` | `auto` | `string` | Compute device: `"auto"`, `"cpu"`, or `"cuda"`. |
| `compute_type` | `int8` | `string` | Quantization precision: `"int8"`, `"float16"`, or `"float32"`. |
| `output_directory` | `data/transcripts` | `Path` | Directory where generated transcripts are stored. |
| `language` | `tr` | `string` | Target transcription language code. |
| `beam_size` | `5` | `int` | Beam search decoding width (1 to 20). |
| `condition_on_previous_text` | `true` | `bool` | Whisper decoding conditioning on earlier generated context. |
| `retention_days` | `30` | `int` | Transcript file retention ceiling in days. |

### 2.8 Text to Speech (`tts`)

| Parameter | Default Value | Type | Description |
|---|---|---|---|
| `enabled` | `true` | `bool` | Master switch for voice synthesis capabilities. |
| `provider` | `antalia_mini` | `string` | Synthesis provider backend (`"antalia_mini"`). |
| `model` | `cloud0day3/antalia-mini` | `string` | Pinned HuggingFace model repository ID. |
| `model_revision` | `8a79528770af2ed5cb6d3b9ac1248d370429f272` | `string` | Immutable Git commit SHA of the model repository. |
| `model_directory` | `null` | `Path | null` | Optional local directory for fully offline model serving. |
| `variant` | `fp32` | `string` | Model weights precision variant: `"fp32"` or `"fp16"`. |
| `sample_rate` | `48000` | `int` | Output audio sample rate in Hz (48000, 24000, 16000, or 8000). |
| `device` | `auto` | `string` | Compute device: `"auto"`, `"cpu"`, or `"cuda"`. |
| `output_directory` | `data/speech` | `Path` | Storage directory for synthesized audio artifacts. |
| `max_characters` | `2000` | `int` | Maximum text length per synthesis request. |
| `steps` | `8` | `int` | Flow-matching ODE integration steps (1 to 8). |
| `cfg` | `2.0` | `float` | Classifier-free guidance scale. |
| `speed` | `0.95` | `float` | Playback / generation speed factor. |
| `seed` | `null` | `int | null` | Random seed for deterministic generation (`null` picks random). |
| `eq` | `true` | `bool` | High-frequency equalizer curve post-filter. |
| `retention_days` | `30` | `int` | Speech audio artifact retention ceiling in days. |
| `timeout_seconds` | `900.0` | `float` | Synthesis inference timeout budget in seconds. |

### 2.9 Vector Search & Matching (`search`)

| Parameter | Default Value | Type | Description |
|---|---|---|---|
| `enabled` | `true` | `bool` | Master toggle for speaker vector search. |
| `backend` | `faiss` | `string` | Search backend: `"faiss"` or `"numpy"`. |
| `metric` | `hybrid` | `string` | Matching metric: `"cosine"`, `"hamming"`, or `"hybrid"`. |
| `top_k` | `5` | `int` | Final ranked candidate count returned to caller. |
| `reference_top_k` | `200` | `int` | Reference vector candidate limit fetched in first-stage search. |
| `centroid_top_k` | `50` | `int` | Centroid candidate limit fetched in first-stage search. |
| `max_candidate_speakers` | `100` | `int` | Candidate speaker pool ceiling for second-stage aggregation. |
| `rerank_top_m` | `3` | `int` | Number of best-matching references reranked per speaker. |
| `reference_evidence_weight` | `0.75` | `float` | Weight of reference match evidence in final similarity (0.0 to 1.0). |
| `centroid_evidence_weight` | `0.25` | `float` | Weight of centroid match evidence in final similarity (0.0 to 1.0). |
| `simhash_bits` | `256` | `int` | Bit width for Hamming / SimHash binary representations (256). |
| `simhash_seed` | `1701` | `int` | Random projection seed for deterministic SimHash computation. |
| `require_calibration` | `false` | `bool` | Whether search fails if a valid calibration file is missing. |
| `hybrid.cosine_weight` | `0.8` | `float` | Cosine similarity component weight in hybrid metric. |
| `hybrid.hamming_weight` | `0.2` | `float` | Hamming similarity component weight in hybrid metric. |
| `on_mismatch` | `fail` | `string` | Action when FAISS dimensions mismatch: `"fail"` or `"rebuild"`. |
| `faiss.index_type` | `flat_ip` | `string` | Index structure: `"flat_ip"`, `"ivf_flat"`, or `"hnsw"`. |
| `faiss.use_gpu` | `false` | `bool` | Whether FAISS GPU acceleration is enabled. |
| `faiss.nlist` | `64` | `int` | Number of IVF clusters (for approximate `ivf_flat` index). |
| `faiss.nprobe` | `4` | `int` | Number of IVF clusters queried per search. |

### 2.10 Identification & Verification Decision Rules (`identification`, `verification`)

> [!IMPORTANT]
> The top-level `similarity_threshold` (`0.70` for identification, `0.54` for verification) only applies to the `cosine` metric.
> When using the default `search.metric: hybrid`, the system reads from `metric_profiles.hybrid` (`0.82` for identification, `0.73` for verification).

| Metric | Identification Threshold | Identification Min Margin (Top1-Top2) | Verification Threshold | Notes |
|---|---|---|---|---|
| **`hybrid`** *(default)* | **`0.82`** | **`0.03`** | **`0.73`** | Default operating point calibrated for Turkish speech. |
| `cosine` | `0.70` | `0.05` | `0.54` | Pairwise 1% FAR threshold on VoxForge Turkish. |
| `l2` | `0.613` | `0.03` | `0.52` | Normalized L2 distance transform threshold. |
| `hamming` | `0.70` | `0.05` | `0.685` | SimHash binary bit-similarity threshold. |

Additional decision settings:
- `identification.open_set: true` — queries not meeting threshold or margin return `UNKNOWN` instead of forcing a false match.
- `identification.min_top1_top2_margin: 0.05` (cosine default) / `0.03` (hybrid default).

### 2.11 Speaker Enrollment (`enrollment`)

| Parameter | Default Value | Type | Description |
|---|---|---|---|
| `aggregation` | `multi_reference` | `string` | Mode: `"multi_reference"`, `"sub_center"`, or `"centroid"`. |
| `max_sub_centers` | `3` | `int` | Maximum sub-centers per speaker when `aggregation: sub_center`. |
| `sub_center_split_threshold` | `0.15` | `float` | Cosine distance partition threshold to split sub-clusters. |
| `min_total_speech_seconds` | `20.0` | `float` | Minimum cumulative speech duration required to complete enrollment. |
| `max_total_speech_seconds` | `180.0` | `float` | Maximum cumulative speech duration processed during enrollment. |
| `spread_sampling` | `true` | `bool` | Whether reference sampling is spread across temporal windows. |
| `spread_window_seconds` | `30.0` | `float` | Window interval for temporal spread sampling. |
| `spread_per_file_seconds` | `12.0` | `float` | Maximum speech taken per file during spread sampling. |
| `min_reference_speech_seconds` | `2.0` | `float` | Minimum speech duration required for an individual reference. |
| `max_clipping_ratio` | `0.05` | `float` | Maximum tolerable audio clipping ratio (5%) before rejecting reference. |
| `duration_saturation_seconds` | `10.0` | `float` | Duration where reference quality weighting saturates (caps at 1.0). |
| `activity_saturation_ratio` | `0.3` | `float` | VAD activity ratio ceiling for quality scoring. |
| `max_active_references` | `32` | `int` | Maximum references retained in index per speaker. |
| `quality_selection_weight` | `0.75` | `float` | Reference selection weight on signal quality. |
| `diversity_selection_weight` | `0.25` | `float` | Reference selection weight on acoustic diversity. |
| `hard_filtering` | `false` | `bool` | Enrollment-only filter skipping IVR/tele-secretary prefixes. |
| `hard_filter_min_seconds` | `120.0` | `float` | Minimum file duration under hard filtering. |
| `hard_filter_tail_seconds` | `60.0` | `float` | Tail window duration analyzed under hard filtering. |
| `register_recordings_split` | `false` | `bool` | Automatically diarize and register all voices in a multi-speaker file. |
| `owner_cluster_similarity` | `0.5` | `float` | Cluster similarity threshold for owner-anchored folder layout. |
| `workers` | `4` | `int` | Parallel CPU worker threads for batch enrollment preprocessing. |

### 2.12 Speaker Management & Deduplication (`speaker_management`)

| Parameter | Default Value | Type | Description |
|---|---|---|---|
| `dedup_enabled` | `true` | `bool` | Toggle for catalog duplicate speaker detection. |
| `duplicate_score_threshold` | `0.95` | `float` | Similarity threshold for suggesting automatic speaker merge. |
| `suggestion_score_threshold` | `0.80` | `float` | Similarity threshold for flagging potential duplicate review. |
| `dedup_metric` | `auto` | `string` | Deprecated no-op; duplicate scans always score with `search.metric`. |

### 2.13 REST API & Runtime Concurrency (`api`)

| Parameter | Default Value | Type | Description |
|---|---|---|---|
| `max_upload_bytes` | `52428800` | `int` | Maximum audio upload file size (50 MiB). |
| `expose_embeddings` | `false` | `bool` | Whether raw float embedding vectors are exposed in REST responses. |
| `allow_local_file_dialog` | `true` | `bool` | Allows desktop GUI file picker on local host. |
| `allowed_data_roots` | `[data]` | `list[Path]` | Filesystem allowlist roots accessible for audio analysis and import. |
| `import_enabled` | `true` | `bool` | UI and API staging of external audio files. |
| `import_url_enabled` | `true` | `bool` | Allows fetching audio from validated external URLs (SSRF screened). |
| `import_url_max_duration_seconds` | `900.0` | `float` | Duration limit (15 min) for remote URL downloads. |
| `import_url_timeout_seconds` | `120.0` | `float` | Network timeout budget for URL downloads. |
| `import_retention_hours` | `72.0` | `float` | Retention period in hours for staged import files (0 keeps forever). |
| `playback_ttl_seconds` | `1800` | `int` | Lifetime (30 minutes) of cached audio playback tokens. |
| `playback_max_entries` | `64` | `int` | Maximum concurrent audio playback entries in memory. |
| `rate_limit_requests` | `0` | `int` | Rate limiting requests per window (0 = disabled in base profile). |
| `rate_limit_window_seconds` | `60.0` | `float` | Time window for rate limiter. |
| `auth_required` | `false` | `bool` | Bearer token authentication requirement (false in base, true in docker). |
| `auth_token_env` | `SESATLAS_API_TOKEN` | `string` | Environment variable name providing the valid API bearer token. |
| `decision_audit` | `true` | `bool` | Logs all identification decisions to append-only JSONL file. |
| `job_history_retention` | `500` | `int` | Maximum finished jobs retained in `jobs.db` before pruning. |
| `inference_executor` | `subprocess` | `string` | Execution isolation: `"subprocess"` (crash-isolated) or `"inline"`. |
| `inference_timeout_seconds` | `600` | `float` | Maximum timeout in seconds for a single isolated inference invocation. |
| `inference_worker_idle_seconds` | `900` | `float` | Idle timeout before warm worker processes are recycled. |
| `inference_workers` | `4` | `int` | Number of warm inference subprocesses maintained for requests. |
| `max_concurrent_jobs` | `8` | `int` | Concurrency ceiling for shared one-shot jobs before 429 status. |
| `max_writer_jobs` | `4` | `int` | Concurrency ceiling for catalog-writing batch jobs (enrollment, benchmark). |
| `intra_job_workers` | `4` | `int` | Worker threads per running batch job. |
| `catalog_maintenance_timeout_seconds` | `30` | `float` | Pause wait budget for catalog writes during active benchmarks. |
| `thread_budget` | `null` | `int | null` | Native OpenMP/MKL thread budget (`null` auto-detects CPU count). |

### 2.14 Stereo Channel Role Detection (`channel_role`)

| Parameter | Default Value | Type | Description |
|---|---|---|---|
| `enabled` | `false` | `bool` | Enables IVR-based stereo channel role detection (`true` in `application-callcenter.yaml`). |
| `reference_speaker_id` | `ROBOT` | `string` | Reserved catalog speaker ID holding IVR TTS reference embeddings. |
| `references_dir` | `null` | `Path \| null` | Optional directory of IVR voice clips used instead of catalog lookup. |
| `head_seconds` | `30.0` | `float` | Maximum un-trimmed head duration (seconds) scanned for the opening IVR announcement. |
| `min_speech_seconds` | `1.0` | `float` | Minimum speech duration (seconds) required to score a channel head. |
| `window_seconds` | `3.0` | `float` | Sliding window length (seconds) for IVR voice embedding extraction. |
| `window_hop_seconds` | `1.5` | `float` | Sliding window hop (seconds) inside the channel head. |
| `max_windows` | `12` | `int` | Maximum earliest sliding windows scored per channel head. |
| `min_score` | `0.55` | `float` | Minimum cosine similarity required to assign our channel; lower scores abstain (`UNDETERMINED`). |
| `min_margin` | `0.10` | `float` | Minimum top-vs-other channel score margin required; narrower margins abstain (`AMBIGUOUS`). |
| `echo_attenuation_db` | `15.0` | `float` | Suppresses windows attenuated by at least this many dB relative to simultaneous audio on the other channel (0 disables). |
