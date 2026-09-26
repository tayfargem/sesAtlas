# Model ve veri artefakt envanteri

Bu dosya Git'e eklenmeyen büyük model/veri dosyalarının yeniden üretilebilir kaydını tutar.
Gerçek artefaktlar `models/` ve `data/raw/` altında kalır; her iki klasör `.gitignore`
kapsamındadır. Checkpoint lisansı ile eğitim verisi lisansı aynı şey değildir;
`THIRD_PARTY_LICENSES.md` ayrıca incelenmelidir.

## Model snapshotları

| Sağlayıcı | Resmi kaynak | Sabit revision | Ana dosya SHA-256 |
|---|---|---|---|
| ReDimNet2-B2 | `PalabraAI/redimnet2` | `cdc875670034dd7068013ca2ab21ec083a040ff8` | `b2-vox2-lm.pt`: `0545a29679a87fe1c662d2bbd05e3b3fe0d1b392832729abaa135e4079a2f77a` |
| CAM++ | `iic/speech_campplus_sv_zh-cn_16k-common` | `a045b2afcaa9c3049c98a9215a2bc274407ab237` | `campplus_cn_common.bin`: `3388cf5fd3493c9ac9c69851d8e7a8badcfb4f3dc631020c4961371646d5ada8` |
| SpeechBrain ECAPA | `speechbrain/spkrec-ecapa-voxceleb` | `0f99f2d0ebe89ac095bcc5903c4dd8f72b367286` | `embedding_model.ckpt`: `0575cb64845e6b9a10db9bcb74d5ac32b326b8dc90352671d345e2ee3d0126a2` |
| sherpa segmentation | official release asset | `official-release-assets` | `model.onnx`: `220ad67ca923bef2fa91f2390c786097bf305bceb5e261d4af67b38e938e1079` |
| sherpa 3D-Speaker embedding | official release asset | `official-release-assets` | `3dspeaker-eres2net-base.onnx`: `1a331345f04805badbb495c775a6ddffcdd1a732567d5ec8b3d5749e3c7a5e4b` |
| Emotion2Vec+ Base | `emotion2vec/emotion2vec_plus_base` | `ff826f296ee8d43eccf03f955defdde668c21648` | Tüm snapshot hashleri yerel manifestte |
| Emotion2Vec+ Large | `emotion2vec/emotion2vec_plus_large` | `6b7a78bba3268a48d87d3d8ebb99f68a93c41d6b` | Tüm snapshot hashleri yerel manifestte |

İndirme örnekleri:

```powershell
.\.venv\Scripts\python.exe scripts\install_project.py
.\.venv\Scripts\python.exe scripts\download_models.py redimnet2
.\.venv\Scripts\python.exe scripts\download_models.py campplus
.\.venv\Scripts\python.exe scripts\download_models.py ecapa
.\.venv\Scripts\python.exe scripts\download_models.py diarization
```

Downloader tüm indirilen dosyaların hashlerini yerel `models/model-manifest.json` dosyasına
yazar. `install_project.py` varsayılan kurulumun CAM++ ve Emotion2Vec+ Base dosyalarını otomatik
olarak çağırır; geçerli manifest ve hashler varsa tekrar indirmez. Bu ayrıntılı manifest çalışma
cache'iyle birlikte ignore edilir; bu dokümanda dağıtım için kritik revision ve ana ağırlık
hashleri tutulur.

## Google FLEURS Türkçe

- Kaynak: `https://huggingface.co/datasets/google/fleurs/tree/main/data/tr_tr`
- Revision: `70bb2e84b976b7e960aa89f1c648e09c59f894dd`
- Lisans: CC-BY-4.0
- Çıkarılmış ses: train 2526, dev 338, test 743; toplam 3607 WAV, 16 kHz

| Dosya | Boyut | SHA-256 |
|---|---:|---|
| `audio-train.tar.gz` | 1,468,477,481 byte | `bb8f81d19282cab8068b915265f60147f84127d37c71ad920fd45409ba5072aa` |
| `audio-test.tar.gz` | 464,259,241 byte | `a7db7a681e4460d2922626bf2037ddc1a9146efba27d78bfc9543250eabc3a09` |
| `audio-dev.tar.gz` | 198,683,867 byte | `7476fc01bc50750f2854dbc1b4fa285f00092808e7e43244e0b978e031cbe712` |
| `train.tsv` | 1,460,325 byte | `3bfbfc3b941c67e09e7943f0189bd2fd3fb011ded03b982e98f87704cd8d8294` |
| `test.tsv` | 447,909 byte | `52adb452a258976a2428da88fe7ac4d9bce27d4c10f9358ba3acf48a9b59577a` |
| `dev.tsv` | 191,300 byte | `4b2ee8cac0eef03788fbb433d8568ac41ef5c2b037968737095ff6ab1e80ec6f` |

FLEURS TSV doğrulanmış speaker ID sağlamaz; speaker-identification ground truth olarak kullanılmaz.

## VoxForge Turkish

- Kaynak: `https://repository.voxforge1.org/downloads/tr/Trunk/Audio/Main/16kHz_16bit/`
- Yerel koşu: 60 speaker etiketi, 989 WAV, anonymous filtrelenmiş
- Downloader: `scripts/download_voxforge_turkish.py`
- Her indirilen `.tgz` URL ve SHA-256 değeri yerel
  `data/raw/voxforge-turkish/download-manifest.json` içinde tutulur.

Tam arşiv manifesti veriyle birlikte ignore edilir; contributor takma adlarını ve onlarca arşiv
hashini kaynak repoya taşımak yerine downloader her indirmede manifesti yeniden üretir.

## LibriSpeech

- Dataset: LibriSpeech `train-clean-5`
- Kaynak: `https://www.openslr.org/31/`
- Yerel hedef: `data/raw/LibriSpeech/train-clean-5/`
- Speaker ID, LibriSpeech klasör yapısındaki ilk sayısal dizinden alınır.

## Git politikası

Git'e eklenmez:

- checkpointler: `.pt`, `.ckpt`, `.onnx`, `.bin`
- veri arşivleri ve çıkarılmış sesler
- gerçek benchmark CSV manifestleri (makine yolu ve speaker metadata içerebilir)
- SQLite, FAISS, enrollment sesleri, embedding `.npy` ve raporlar

Git'e eklenir:

- downloader/preparation scriptleri
- bu revision/hash envanteri
- lisans notları
- relative placeholder kullanan `*.example.csv` şablonları
