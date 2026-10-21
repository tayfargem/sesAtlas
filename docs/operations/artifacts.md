# Model and data artifact inventory

Status verified: 0.126.5 working tree (2026-10-21)

This file keeps the reproducible record of the large model/data files that are not committed to Git. The real artifacts stay under `models/` and `data/raw/`; both folders are in `.gitignore`. The
checkpoint licence and the training-data licence are not the same thing; `THIRD_PARTY_LICENSES.md` must be reviewed separately.

## Model snapshots

| Provider | Official source | Pinned revision | Main file SHA-256 |
|---|---|---|---|
| ReDimNet2-B2 | `PalabraAI/redimnet2` | `cdc875670034dd7068013ca2ab21ec083a040ff8` | `b2-vox2-lm.pt`: `0545a29679a87fe1c662d2bbd05e3b3fe0d1b392832729abaa135e4079a2f77a` |
| CAM++ | `iic/speech_campplus_sv_zh-cn_16k-common` | `a045b2afcaa9c3049c98a9215a2bc274407ab237` | `campplus_cn_common.bin`: `3388cf5fd3493c9ac9c69851d8e7a8badcfb4f3dc631020c4961371646d5ada8` |
| SpeechBrain ECAPA | `speechbrain/spkrec-ecapa-voxceleb` | `0f99f2d0ebe89ac095bcc5903c4dd8f72b367286` | `embedding_model.ckpt`: `0575cb64845e6b9a10db9bcb74d5ac32b326b8dc90352671d345e2ee3d0126a2` |
| sherpa segmentation | official release asset | `official-release-assets` | `model.onnx`: `220ad67ca923bef2fa91f2390c786097bf305bceb5e261d4af67b38e938e1079` |
| sherpa 3D-Speaker embedding | official release asset | `official-release-assets` | `3dspeaker-eres2net-base.onnx`: `1a331345f04805badbb495c775a6ddffcdd1a732567d5ec8b3d5749e3c7a5e4b` |
| Emotion2Vec+ Base | `emotion2vec/emotion2vec_plus_base` | `ff826f296ee8d43eccf03f955defdde668c21648` | Every snapshot hash is in the local manifest |
| Emotion2Vec+ Large | `emotion2vec/emotion2vec_plus_large` | `6b7a78bba3268a48d87d3d8ebb99f68a93c41d6b` | Every snapshot hash is in the local manifest |
| FireRedVAD (VAD) | `FireRedTeam/FireRedVAD` | `7990aaccc6b7aec1e527743bd30201f2c4a03b8c` | `VAD/cmvn.ark` + `VAD/model.pth.tar`; every snapshot hash is in the local manifest |
| Antalia-2 Mini | `cloud0day3/antalia-mini` | `8a79528770af2ed5cb6d3b9ac1248d370429f272` | Every snapshot hash is in the local manifest |

Download examples:

```powershell
.\.venv\Scripts\python.exe scripts\install_project.py
.\.venv\Scripts\python.exe scripts\download_models.py redimnet2
.\.venv\Scripts\python.exe scripts\download_models.py campplus
.\.venv\Scripts\python.exe scripts\download_models.py fireredvad
.\.venv\Scripts\python.exe scripts\download_models.py ecapa
.\.venv\Scripts\python.exe scripts\download_models.py diarization
.\.venv\Scripts\python.exe scripts\download_models.py antalia_mini
```

The downloader writes the hashes of every downloaded file into the local `models/model-manifest.json`. `install_project.py` invokes the default install's CAM++, Emotion2Vec+ Base and FireRedVAD files
automatically; it does not re-download them when a valid manifest and hashes exist. That detailed manifest is ignored together with the run cache; this document keeps the distribution-critical
revisions and main-weight hashes.

## Google FLEURS Turkish

- Source: `https://huggingface.co/datasets/google/fleurs/tree/main/data/tr_tr`
- Revision: `70bb2e84b976b7e960aa89f1c648e09c59f894dd`
- Licence: CC-BY-4.0
- Extracted audio: train 2526, dev 338, test 743; 3607 WAV in total, 16 kHz

| File | Size | SHA-256 |
|---|---:|---|
| `audio-train.tar.gz` | 1,468,477,481 bytes | `bb8f81d19282cab8068b915265f60147f84127d37c71ad920fd45409ba5072aa` |
| `audio-test.tar.gz` | 464,259,241 bytes | `a7db7a681e4460d2922626bf2037ddc1a9146efba27d78bfc9543250eabc3a09` |
| `audio-dev.tar.gz` | 198,683,867 bytes | `7476fc01bc50750f2854dbc1b4fa285f00092808e7e43244e0b978e031cbe712` |
| `train.tsv` | 1,460,325 bytes | `3bfbfc3b941c67e09e7943f0189bd2fd3fb011ded03b982e98f87704cd8d8294` |
| `test.tsv` | 447,909 bytes | `52adb452a258976a2428da88fe7ac4d9bce27d4c10f9358ba3acf48a9b59577a` |
| `dev.tsv` | 191,300 bytes | `4b2ee8cac0eef03788fbb433d8568ac41ef5c2b037968737095ff6ab1e80ec6f` |

The FLEURS TSV does not provide a verified speaker ID; it is not used as speaker-identification ground truth.

## VoxForge Turkish

- Source: `https://repository.voxforge1.org/downloads/tr/Trunk/Audio/Main/16kHz_16bit/`
- Local run: 60 speaker labels, 989 WAV, anonymous filtered
- Downloader: `scripts/download_voxforge_turkish.py`
- The URL and SHA-256 value of every downloaded `.tgz` is kept in the local
  `data/raw/voxforge-turkish/download-manifest.json`.

The full archive manifest is ignored together with the data; instead of carrying contributor handles and dozens of archive hashes into the source repo, the downloader regenerates the manifest on every
download.

## LibriSpeech

- Dataset: LibriSpeech `train-clean-5`
- Source: `https://www.openslr.org/31/`
- Local target: `data/raw/LibriSpeech/train-clean-5/`
- The speaker ID is taken from the first numeric directory in the LibriSpeech folder layout.

## Git policy

Not committed to Git:

- checkpoints: `.pt`, `.ckpt`, `.onnx`, `.bin`
- data archives and extracted audio
- real benchmark CSV manifests (can contain the machine path and speaker metadata)
- SQLite, FAISS, enrollment audio, embedding `.npy` and reports

Committed to Git:

- the downloader/preparation scripts
- this revision/hash inventory
- the licence notes
- the `*.example.csv` templates using a relative placeholder
