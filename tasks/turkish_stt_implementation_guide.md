# Turkish Voice Processing Platform -- STT Implementation Guide

> **Version:** 1.0 | **Date:** 2026-05-06  
> **Audience:** LLM / NLP Developers integrating STT into an existing Turkish processing toolkit  
> **Scope:** Open-source models, datasets, benchmarks, and production-ready integration patterns

---

## 1. Executive Summary

This guide provides a developer-oriented roadmap for integrating Speech-to-Text (STT / ASR) capabilities into a Turkish voice processing platform. It focuses on **three production-ready, open-source models** specialized for Turkish, complete with code samples, dataset requirements, and evaluation benchmarks.

### Key Design Principles
- **Modularity:** Each STT engine is wrapped behind a unified interface so models can be swapped without changing downstream pipeline code.
- **Benchmark-Driven:** All recommendations are grounded in reproducible WER/CER metrics on Turkish test sets.
- **Scalability:** Covers batch (file) processing, streaming (real-time), and edge (on-device) deployment paths.

---

## 2. Top 3 Turkish STT Models (Ranked)

### 2.1 Model A: Faster-Whisper Small Turkish (`ogulcanakca/faster-whisper-small-tr`)

| Attribute | Detail |
|---|---|
| **Architecture** | Whisper Small (244M) -> CTranslate2 INT8 optimized |
| **License** | MIT |
| **Turkish WER** | ~8-10% (estimated on Common Voice TR) |
| **Speed** | **19.2x faster** than base Whisper via CTranslate2; ~0.54s per 30s clip |
| **VRAM** | ~2-3 GB (INT8) |
| **Best For** | **Default choice** -- balanced accuracy, speed, and ease of integration |
| **HuggingFace** | `ogulcanakca/faster-whisper-small-tr` |

**Why it leads:** This is a community-fine-tuned Whisper Small model optimized with CTranslate2 for Turkish. It delivers near-real-time transcription with minimal resource footprint, making it ideal for production pipelines processing large volumes of Turkish audio (news, podcasts, call center recordings).

**Trade-offs:**
- Slightly lower accuracy than Large V3 variants on noisy audio.
- English-only fine-tuning base; Turkish gains come from post-training on Turkish datasets.

---

### 2.2 Model B: Wav2Vec 2.0 XLS-R Turkish (`mpoyraz/wav2vec2-xls-r-300m-cv7-turkish`)

| Attribute | Detail |
|---|---|
| **Architecture** | Wav2Vec 2.0 XLS-R (300M) + CTC decoder |
| **License** | Apache 2.0 |
| **Turkish WER** | **8.62%** on Common Voice 7 Turkish test split |
| **Speed** | High throughput on GPU; slower than Whisper on CPU |
| **VRAM** | ~4-6 GB |
| **Best For** | **Research & fine-tuning** -- best documented WER on Turkish benchmarks; ideal for custom domain adaptation |
| **HuggingFace** | `mpoyraz/wav2vec2-xls-r-300m-cv7-turkish` |

**Why it matters:** This model holds one of the strongest published WER scores on Turkish Common Voice data. The CTC architecture makes it highly suitable for further fine-tuning on domain-specific Turkish corpora (e.g., legal, medical, broadcast news). It is also fully open under Apache 2.0, making it safe for commercial redistribution.

**Trade-offs:**
- Requires audio preprocessing (resampling to 16kHz mono).
- No built-in punctuation or timestamping (must be added post-processing).
- Less robust to noisy/reverberant audio compared to Whisper variants.

---

### 2.3 Model C: Whisper Large V3 Turkish Noisy (`Cosmobillian/turkish_whisper_for_noisy_datas_v1`)

| Attribute | Detail |
|---|---|
| **Architecture** | Whisper Large V3 (1.55B) fine-tuned on noisy Turkish speech |
| **License** | MIT |
| **Turkish WER** | Competitive; optimized for real-world noise rather than clean benchmarks |
| **Speed** | Slower (~4-6x real-time on A100); use `large-v3-turbo` base for speed |
| **VRAM** | ~10 GB (FP16) |
| **Best For** | **Noisy / real-world audio** -- YouTube clips, street recordings, mobile microphone input, call center audio |
| **HuggingFace** | `Cosmobillian/turkish_whisper_for_noisy_datas_v1` |

**Why it matters:** Standard ASR models are trained on clean studio recordings. This model is explicitly fine-tuned on noisy Turkish speech captured from mobile devices, cheap microphones, and outdoor environments. If your pipeline ingests audio from YouTube videos, social media, or telephony, this is the most robust choice.

**Trade-offs:**
- High compute cost; not suitable for edge deployment.
- Large model size increases cold-start latency.

---

## 3. Architecture & Integration Patterns

### 3.1 Unified STT Interface (Adapter Pattern)

All three models are wrapped behind a single `TurkishSTTEngine` interface. This ensures your LLM pipeline remains agnostic to the underlying ASR backend.

```python
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import List, Optional, Union
from pathlib import Path
import numpy as np


@dataclass
class TranscriptSegment:
    """A single timed transcript segment."""
    start: float          # seconds
    end: float            # seconds
    text: str
    confidence: Optional[float] = None


@dataclass
class STTResult:
    """Container for STT output."""
    text: str
    segments: List[TranscriptSegment]
    language: str = "tr"
    processing_time_sec: float = 0.0
    model_name: str = ""


class TurkishSTTEngine(ABC):
    """Abstract base for all Turkish STT backends."""

    @abstractmethod
    def transcribe(
        self,
        audio: Union[str, Path, np.ndarray],
        sample_rate: int = 16000,
        return_timestamps: bool = True,
        **kwargs
    ) -> STTResult:
        """Transcribe audio to Turkish text.

        Args:
            audio: File path or numpy array of audio samples.
            sample_rate: Sampling rate in Hz (ignored if file path).
            return_timestamps: Whether to return word/segment-level timestamps.
            **kwargs: Backend-specific options (e.g., beam_size, temperature).
        """
        pass

    @abstractmethod
    def supports_streaming(self) -> bool:
        """Return True if this engine supports real-time streaming."""
        pass
```

### 3.2 Concrete Implementations

#### A. Faster-Whisper Turkish Engine

```python
import time
import numpy as np
from faster_whisper import WhisperModel


class FasterWhisperTurkishEngine(TurkishSTTEngine):
    """Production-grade Turkish STT using Faster-Whisper."""

    def __init__(
        self,
        model_id: str = "ogulcanakca/faster-whisper-small-tr",
        device: str = "cuda",
        compute_type: str = "int8",
        beam_size: int = 5,
    ):
        self.model = WhisperModel(
            model_id,
            device=device,
            compute_type=compute_type,
        )
        self.beam_size = beam_size
        self.model_name = model_id

    def transcribe(
        self,
        audio,
        sample_rate: int = 16000,
        return_timestamps: bool = True,
        **kwargs
    ) -> STTResult:
        t0 = time.perf_counter()

        segments, info = self.model.transcribe(
            audio,
            beam_size=self.beam_size,
            language="tr",
            condition_on_previous_text=True,
            word_timestamps=return_timestamps,
            **kwargs
        )

        segments_list = []
        full_text_parts = []
        for seg in segments:
            full_text_parts.append(seg.text)
            segments_list.append(
                TranscriptSegment(
                    start=seg.start,
                    end=seg.end,
                    text=seg.text.strip(),
                    confidence=getattr(seg, "avg_logprob", None),
                )
            )

        return STTResult(
            text=" ".join(full_text_parts).strip(),
            segments=segments_list,
            language="tr",
            processing_time_sec=round(time.perf_counter() - t0, 3),
            model_name=self.model_name,
        )

    def supports_streaming(self) -> bool:
        return False  # Faster-Whisper is file/batch only
```

#### B. Wav2Vec 2.0 Turkish Engine

```python
import torch
import torchaudio
from transformers import Wav2Vec2ForCTC, Wav2Vec2Processor


class Wav2VecTurkishEngine(TurkishSTTEngine):
    """Research-grade Turkish STT using Wav2Vec 2.0 XLS-R."""

    def __init__(
        self,
        model_id: str = "mpoyraz/wav2vec2-xls-r-300m-cv7-turkish",
        device: str = "cuda" if torch.cuda.is_available() else "cpu",
    ):
        self.processor = Wav2Vec2Processor.from_pretrained(model_id)
        self.model = Wav2Vec2ForCTC.from_pretrained(model_id).to(device)
        self.model.eval()
        self.device = device
        self.model_name = model_id

    def _load_audio(self, audio, target_sr: int = 16000):
        if isinstance(audio, (str, Path)):
            waveform, sr = torchaudio.load(str(audio))
        else:
            waveform = torch.tensor(audio).unsqueeze(0).float()
            sr = target_sr

        # Resample to 16kHz mono
        if sr != target_sr:
            resampler = torchaudio.transforms.Resample(sr, target_sr)
            waveform = resampler(waveform)
        if waveform.shape[0] > 1:
            waveform = waveform.mean(dim=0, keepdim=True)
        return waveform.squeeze().numpy()

    def transcribe(
        self,
        audio,
        sample_rate: int = 16000,
        return_timestamps: bool = False,  # CTC models do not natively support timestamps
        **kwargs
    ) -> STTResult:
        t0 = time.perf_counter()
        audio_array = self._load_audio(audio, target_sr=16000)

        inputs = self.processor(
            audio_array,
            sampling_rate=16000,
            return_tensors="pt",
            padding=True,
        )

        with torch.no_grad():
            logits = self.model(
                inputs.input_values.to(self.device)
            ).logits

        pred_ids = torch.argmax(logits, dim=-1)
        text = self.processor.batch_decode(pred_ids)[0]

        # Optional: add Turkish punctuation restoration via a separate LLM step
        return STTResult(
            text=text,
            segments=[TranscriptSegment(start=0.0, end=len(audio_array)/16000, text=text)],
            language="tr",
            processing_time_sec=round(time.perf_counter() - t0, 3),
            model_name=self.model_name,
        )

    def supports_streaming(self) -> bool:
        return False
```

#### C. Noisy Whisper Turkish Engine

```python
from transformers import pipeline
import torch


class NoisyWhisperTurkishEngine(TurkishSTTEngine):
    """Robust Turkish STT for noisy real-world audio."""

    def __init__(
        self,
        model_id: str = "Cosmobillian/turkish_whisper_for_noisy_datas_v1",
        device: str = "cuda" if torch.cuda.is_available() else "cpu",
    ):
        self.pipe = pipeline(
            "automatic-speech-recognition",
            model=model_id,
            device=0 if device == "cuda" else -1,
            torch_dtype=torch.float16 if device == "cuda" else torch.float32,
        )
        self.model_name = model_id

    def transcribe(
        self,
        audio,
        sample_rate: int = 16000,
        return_timestamps: bool = True,
        **kwargs
    ) -> STTResult:
        t0 = time.perf_counter()

        result = self.pipe(
            str(audio) if isinstance(audio, (str, Path)) else audio,
            return_timestamps="word" if return_timestamps else False,
            generate_kwargs={"language": "turkish", "task": "transcribe"},
        )

        text = result.get("text", "")
        segments = []
        if return_timestamps and "chunks" in result:
            for chunk in result["chunks"]:
                segments.append(
                    TranscriptSegment(
                        start=chunk["timestamp"][0] or 0.0,
                        end=chunk["timestamp"][1] or 0.0,
                        text=chunk["text"].strip(),
                    )
                )
        else:
            segments = [TranscriptSegment(start=0.0, end=0.0, text=text)]

        return STTResult(
            text=text,
            segments=segments,
            language="tr",
            processing_time_sec=round(time.perf_counter() - t0, 3),
            model_name=self.model_name,
        )

    def supports_streaming(self) -> bool:
        return False
```

### 3.3 Factory & Pipeline Integration

```python
class TurkishSTTFactory:
    """Factory to instantiate the right engine based on use case."""

    ENGINES = {
        "fast": FasterWhisperTurkishEngine,
        "accurate": Wav2VecTurkishEngine,
        "noisy": NoisyWhisperTurkishEngine,
    }

    @classmethod
    def create(cls, profile: str = "fast", **kwargs) -> TurkishSTTEngine:
        if profile not in cls.ENGINES:
            raise ValueError(f"Unknown profile: {profile}. Choose from {list(cls.ENGINES.keys())}")
        return cls.ENGINES[profile](**kwargs)


# -- Example: integrate into your existing LLM toolkit --
class TurkishVoicePipeline:
    """End-to-end pipeline: Audio -> STT -> LLM -> Response."""

    def __init__(self, stt_profile: str = "fast"):
        self.stt = TurkishSTTFactory.create(stt_profile)
        # self.llm = YourTurkishLLM()  # plug in your existing LLM

    def process(self, audio_path: str) -> dict:
        # Step 1: STT
        stt_result = self.stt.transcribe(audio_path)

        # Step 2: Pass to LLM (example)
        # llm_response = self.llm.generate(stt_result.text)

        return {
            "transcript": stt_result.text,
            "segments": [
                {"start": s.start, "end": s.end, "text": s.text}
                for s in stt_result.segments
            ],
            "meta": {
                "model": stt_result.model_name,
                "processing_time_sec": stt_result.processing_time_sec,
            },
        }
```

---

## 4. Required Datasets & Benchmarks

### 4.1 Training / Fine-Tuning Datasets

| Dataset | Size | Content | License | Use Case |
|---|---|---|---|---|
| **Mozilla Common Voice Turkish** | ~2,000+ hrs (v26) | Crowdsourced read speech | CC-0 | General-domain training & evaluation |
| **Turkish Speech Corpus (TSC)** | 218 hrs | Read speech, 186K utterances | Academic | Turkish-specific acoustic modeling |
| **METU Turkish Microphone Speech** | 5.6 hrs | 4,769 recordings, 193 speakers | Academic | Low-resource baseline / testing |
| **FLEURS Turkish** | ~10 hrs | Parallel sentences across 102 languages | CC-BY-SA 4.0 | Multilingual evaluation |
| **mu-Bench Turkish** | 4,270 utterances | Real customer service calls (8kHz) | Open | Real-world phone conversation evaluation |

**Key insight:** Common Voice is the dominant open dataset for Turkish ASR. Most community models (including the three recommended above) are fine-tuned on Common Voice Turkish splits. For domain-specific improvement (e.g., legal, medical, news), you will need to collect and annotate in-domain audio.

### 4.2 Evaluation Benchmarks & Metrics

| Benchmark | Metric | Turkish Coverage | Notes |
|---|---|---|---|
| **Common Voice TR Test Split** | WER / CER | Primary | Standard benchmark; models report CV7 or CV8 TR test WER |
| **Open ASR Leaderboard** | WER + RTFx | Included in multilingual track | Reproducible evaluation on standardized test sets |
| **Turkish ASR Leaderboard (HF)** | WER per model | Turkish-specific | Community-driven leaderboard comparing Turkish models |
| **mu-Bench** | WER + UER (Utterance Error Rate) | Real phone calls | Measures meaning-changing errors, not just surface WER |
| **METU-1.0 / TSC** | WER / CER | Clean read speech | Academic baseline for Turkish ASR research |

**Critical Metrics:**
- **WER (Word Error Rate):** Primary accuracy metric. Turkish WER benchmarks range from ~7.75% (best fine-tuned Whisper Small) to ~22% (older baselines).
- **CER (Character Error Rate):** More granular than WER for agglutinative languages like Turkish where word boundaries are less informative.
- **RTFx (Inverse Real-Time Factor):** Throughput metric. Higher = faster. Production targets: RTFx > 100 for batch, > 1000 for high-throughput pipelines.
- **UER (Utterance Error Rate):** Emerging metric from mu-Bench that isolates semantically meaningful errors from harmless disfluencies.

### 4.3 Turkish-Specific Evaluation Considerations

Turkish is an **agglutinative language** with rich morphology. This impacts ASR evaluation:

1. **Word boundary ambiguity:** A single "word" in Turkish can contain multiple morphemes (e.g., `evlerimizden` = "from our houses"). Standard WER may over-penalize partial morpheme errors.
2. **Vowel harmony:** ASR errors often violate Turkish vowel harmony rules. Consider adding a post-processing language model or morphological analyzer to correct these.
3. **Case sensitivity:** Turkish uses dotted/dotless I (`I/i` vs `I/i`). Ensure your text normalization preserves these distinctions during evaluation.
4. **Punctuation:** Turkish uses comma and period similarly to English, but question structures differ. Whisper models handle punctuation well; Wav2Vec models require a separate punctuation restoration step.

---

## 5. Evaluation Script

```python
"""
Evaluate any TurkishSTTEngine against a labeled test set.
Expected format: a CSV with columns [audio_path, reference_text]
"""

import csv
import jiwer
from pathlib import Path
from typing import Optional


def normalize_turkish_text(text: str) -> str:
    """Normalize Turkish text for fair WER comparison."""
    text = text.lower().strip()
    # Remove extra whitespace
    text = " ".join(text.split())
    # Optional: remove punctuation if comparing against unpunctuated references
    # text = text.replace(",", "").replace(".", "")
    return text


def evaluate_engine(
    engine: TurkishSTTEngine,
    test_csv: str,
    output_csv: Optional[str] = None,
) -> dict:
    references = []
    hypotheses = []
    details = []

    with open(test_csv, "r", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            audio_path = row["audio_path"]
            ref = normalize_turkish_text(row["reference_text"])

            result = engine.transcribe(audio_path, return_timestamps=False)
            hyp = normalize_turkish_text(result.text)

            references.append(ref)
            hypotheses.append(hyp)
            details.append({
                "audio": audio_path,
                "reference": ref,
                "hypothesis": hyp,
                "processing_time": result.processing_time_sec,
            })

    wer = jiwer.wer(references, hypotheses)
    cer = jiwer.cer(references, hypotheses)

    if output_csv:
        with open(output_csv, "w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=details[0].keys())
            writer.writeheader()
            writer.writerows(details)

    return {
        "wer": round(wer * 100, 2),
        "cer": round(cer * 100, 2),
        "samples": len(references),
    }


# Usage:
# engine = TurkishSTTFactory.create("fast")
# metrics = evaluate_engine(engine, "turkish_test_set.csv", "results.csv")
# print(f"WER: {metrics['wer']}%, CER: {metrics['cer']}%")
```

---

## 6. Performance Optimization

| Technique | Impact | When to Use |
|---|---|---|
| **INT8 Quantization** (CTranslate2) | 2x speedup, ~0.5% WER loss | Always for Faster-Whisper production |
| **Batch Processing** | Linear throughput scaling | Processing archives of audio files |
| **VAD Pre-segmentation** (Silero / pyannote) | Reduces silence processing | Long recordings with pauses |
| **GPU Batching** | 3-5x throughput increase | Wav2Vec / Whisper on A100/V100 |
| **CPU Offload (ONNX)** | Edge deployment | Mobile or on-premise without GPU |
| **Language Model Rescoring** | 5-15% WER reduction | Wav2Vec outputs; use KenLM or neural LM |

---

## 7. Deployment Matrix

| Deployment Target | Recommended Model | Compute | Notes |
|---|---|---|---|
| **Cloud API (high throughput)** | Faster-Whisper Small TR (INT8) | 1x A10G / T4 | Docker + FastAPI; batch requests |
| **Cloud API (max accuracy)** | Noisy Whisper Large V3 TR | 1x A100 40GB | For premium transcription tier |
| **On-premise server** | Faster-Whisper Small TR | CPU (AVX2) or GPU | No internet required |
| **Edge / mobile** | Vosk Turkish Small | Raspberry Pi 4 / mobile CPU | ~50MB model, fully offline |
| **Research / fine-tuning** | Wav2Vec XLS-R 300M TR | 1x A100 | Best starting point for domain adaptation |

---

## 8. Dependencies

```text
# Core
faster-whisper>=1.0.0
transformers>=4.40.0
torch>=2.1.0
torchaudio>=2.1.0

# Evaluation
jiwer>=3.0.0

# Optional: VAD pre-segmentation
silero-vad>=4.0.0

# Optional: ONNX for edge
optimum[onnxruntime]>=1.20.0
```

---

## 9. Quick-Start Checklist

- [ ] Install dependencies (`pip install -r requirements.txt`)
- [ ] Download at least one model: `ogulcanakca/faster-whisper-small-tr` (default)
- [ ] Prepare a Turkish test set (Common Voice TR test split or in-domain samples)
- [ ] Run evaluation script to establish baseline WER/CER
- [ ] Integrate `TurkishSTTFactory` into your existing LLM pipeline
- [ ] (Optional) Fine-tune Wav2Vec on your domain-specific Turkish audio
- [ ] (Optional) Add VAD pre-segmentation for long-form audio

---

## 10. References & Further Reading

1. **Open ASR Leaderboard** -- https://hf.co/spaces/hf-audio/open_asr_leaderboard
2. **Turkish ASR Leaderboard (HF)** -- https://hf.co/spaces/ysdede/turkish_asr_leaderboard
3. **Mozilla Common Voice Turkish** -- https://commonvoice.mozilla.org/tr
4. **mu-Bench: Multilingual Transcription Benchmark** -- Sierra AI, 2026
5. **ASR Leaderboard: Reproducible Evaluation** -- Srivastav et al., arXiv 2026
6. **Whisper: Robust Speech Recognition via Large-Scale Weak Supervision** -- Radford et al., OpenAI 2022
7. **Wav2Vec 2.0: A Framework for Self-Supervised Learning of Speech Representations** -- Baevski et al., Meta 2020
8. **DeepTurkish ASR** -- Goermez et al., PMC 2024 (Turkish-specific ASR research with METU/TSC datasets)

---

*End of Guide*
