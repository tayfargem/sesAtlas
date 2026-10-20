# Speaker features and embedding models

Status verified: 0.106.2 working tree (2026-10-16)

## How is the "speaker character" extracted?

This project does not extract hand-picked pitch, formant, age or gender fields. During training, the neural network learns to keep samples of the same speaker close and different speakers apart, and
it turns the waveform into a fixed-length **speaker embedding** vector. No single component of the vector corresponds to a human-nameable property; the information is a distributed, learned latent
representation.

The embedding can draw on vocal tract/resonance, pitch behaviour, speech rhythm and spectro-temporal patterns. Even so, microphone, room, codec, noise, illness, emotion and the language spoken also
move the vector. The result is therefore not an "immutable biological fingerprint".

## Common adapter contract

Every model implements the `SpeakerEmbedder` interface:

```python
embed(audio: np.ndarray, sample_rate: int) -> np.ndarray
embed_batch(audio: Sequence[np.ndarray], sample_rate: int) -> np.ndarray
dimension: int
model_key: str
```

The pipeline supplies 16 kHz mono segments. The output is cast to `float32`, the real dimension is read from the model output, and the common `normalize_l2` helper maps it to unit norm. The dimension
is never hard-coded.

## ReDimNet2-B2

- The official local PyTorch `torch.hub` entry is used.
- Checkpoint used here: `b2`, `train_type=lm`, VoxCeleb2-based weights.
- ReDimNet2 extends the dimension-reshaping approach between 1D and 2D paths with time-axis
  pooling; B2 was chosen for the accuracy/compute balance.
- Official source: [PalabraAI/ReDimNet2](https://github.com/PalabraAI/redimnet2)

## CAM++ / 3D-Speaker

- The ModelScope `speaker_verification` pipeline is called with `output_emb=True`.
- Checkpoint: `iic/speech_campplus_sv_zh-cn_16k-common`.
- CAM++ is one of the speaker verification models in the 3D-Speaker ecosystem. The official
  toolkit also offers CAM++, ERes2Net, ECAPA-TDNN, ResNet and diarization recipes.
- Official source: [modelscope/3D-Speaker](https://github.com/modelscope/3D-Speaker)

## ECAPA-TDNN / SpeechBrain

- `EncoderClassifier.from_hparams` loads only from the local cache with network access
  disabled.
- Checkpoint: `speechbrain/spkrec-ecapa-voxceleb`.
- ECAPA-TDNN strengthens the TDNN speaker embedding approach with channel attention,
  multi-scale temporal features and attentive statistics pooling.
- Model card: [SpeechBrain ECAPA VoxCeleb](https://huggingface.co/speechbrain/spkrec-ecapa-voxceleb)

## Producing one profile from segments

1. VAD or diarization determines the speech segments.
2. Segments below `embedding.min_segment_seconds` are dropped.
3. Every usable segment is embedded separately and L2-normalized.
4. With the default `embedding.segment_aggregation: duration_weighted_centroid`, longer
   segments carry more weight (`centroid` is the unweighted alternative).
5. The mean centroid is L2-normalized again.

Enrollment applies two-level aggregation: segments within one reference are merged with duration weighting, and the selected references are merged again with quality-score weights. The weighting
details and their rationale are in [enrollment-and-persistence.md](enrollment-and-persistence.md#two-level-centroid).

## Multi-model state: what exists today

The current implementation does **not** merge ReDimNet2, CAM++ and ECAPA into one speaker vector. Each model has its own `model_key`, embedding dimension, SQLite profiles and search index. The
benchmark runs the same enrollment/test files for every model in an isolated temporary catalog. Switching models requires enrolling again for that model.

The separation matters: sending a ReDimNet2 query against a CAM++ profile is mathematically and semantically invalid; even with equal dimensions, the embedding spaces are not the same.

## Multi-model alternatives

### 1. Score-level fusion — the recommended first extension

Each model produces a cosine score against its own profile. On a calibration set the scores are mapped to a common scale and combined with a weighted average / logistic regression.

```text
ReDimNet2 score ─┐
CAM++ score ─────┼─> calibration + weighted fusion ─> final decision
ECAPA score ─────┘
```

The advantage is that it never mixes different embedding dimensions and keeps per-model error observable. The disadvantage is that it requires the enrollment and inference cost of all three models.

### 2. Embedding concatenation

Normalized vectors can be concatenated and re-normalized. But the models differ in dimension and variance, so PCA/whitening and model weighting would be required; otherwise the high-dimensional model
dominates the score. It needs a new combined profile type and enrollment from scratch.

### 3. Learned fusion

A logistic regression, small MLP or PLDA-like scorer can be learned from same/different trials. It carries the highest potential but requires a separate train/calibration/test split, enough speaker
diversity and overfitting control.

### 4. Model routing

The best model per telephone audio, far microphone or language/domain can be chosen by a quality signal. It reduces compute; a routing error becomes a new risk.

## Privacy

The embedding is not raw audio, but it is a biometric representation designed to match a person. In this project the embeddings, the SQLite database, the FAISS index and raw audio are kept out of Git.
Production needs access control, encryption, retention and deletion policy designed separately.

## Package boundary

See [README.md](README.md#package-boundary-and-the-speakerengine-facade) for the `sa_speaker` package boundary and the `SpeakerEngine` facade.
