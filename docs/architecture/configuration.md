# Configuration Profiles (shipped yaml layout)

> **Shipped files:** `config/base.yaml` (full schema), `config/application-docker.yaml`
> (Docker env-var relocation via `${SPEAKER_DATA_DIR:-/data}` / `${SPEAKER_MODEL_DIR:-/models}`),
> `config/application-callcenter.yaml` (robust call-center telephony) and
> `config/demo.yaml` (deterministic fake providers — weight-free demos and tests).

## Override syntax

Both forms are supported (recommend `--set` for scripts, sugar for ad-hoc shells):

```bash
--set key.subkey=value          # preferred, e.g. --set app.mode=benchmark
--key.subkey value               # sugar, e.g. --app.mode benchmark
--set benchmark.models=a,b,c     # lists as comma-separated; also accepts YAML [a, b]
```

Nested mappings are deep-merged; lists/scalars are replaced before Pydantic `ApplicationConfig`
validation (`src/sa_app/config/loader.py: _apply_overrides`). Types are inferred via
`yaml.safe_load` (`true`/`false`, ints, floats, `null`). Unknown dotted keys fail with
`extra="forbid"`.

All wrappers (`speaker-recognition`, `scripts/rebuild_index.py`, `scripts/calibrate_threshold.py`,
`scripts/prepare_dataset.py`) accept `--set` / sugar plus `--config` (default `config/base.yaml`).
`SPEAKER_CONFIG` still selects a file; `.gui-local.json` (UI “Save and apply”) is auto-preferred
unless `SPEAKER_CONFIG` is set (`loader.py: _resolve_default_config`).

## Çağrı merkezi (call-center) profili

`config/application-callcenter.yaml`, `base.yaml` üzerine şu farkları uygular:

- `audio.channel_mode: mono` + `audio.prefer_channel_separation: false` — kanal ayrımına güvenilmez;
  kayıt tek akışa indirilir.
- `audio.mono_merge: energy_select` — stereo kanallardan her pencerede daha parlak olanı seçilir;
  kanal sınırları değişse bile çapraz konuşma kaybolmaz.
- `audio.analysis_window_origin: tail` + `audio.analysis_window_seconds: 180` — çağrı başındaki
  robot/IVR eleme amacıyla yalnız son 3 dakika işlenir.
- `audio.max_duration_seconds: 1800` + `over_duration_policy: truncate` — 30 dakikaya kadar kayıt,
  kesme politikası son çare olarak kalır.
- `diarization.enabled: true`, `min_speakers: 2`, `max_speakers: 6` — her kayıttaki konuşmacılar
  diyarlama ile ayrıştırılır; kanal bazlı kimlik varsayımı yoktur.

Bu profildeki `analysis_window_*`, `max_duration_seconds`/`over_duration_policy` ve
`min_file_duration_seconds`/`min_file_size_bytes`/`skip_policy` değerleri yalnız **konuşmacı
kaydı** sırasında uygulanır; benchmark, tek dosya inference ve duygu analizi dosyanın tamamını
bu kurallar olmadan işler.

Eşdeğer tek satır:

```bash
speaker-recognition --config config/application-callcenter.yaml identify sample.wav
```

## One-line launch equivalents

Base is `config/base.yaml`:

```bash
# default (old application.yaml) – no overrides
speaker-recognition --config config/base.yaml identify sample.wav
uvicorn sa_app.api.app:app  # SPEAKER_CONFIG defaults to base.yaml / .gui-local.json
```

### Benchmark

```bash
speaker-recognition --config config/base.yaml \
  --set app.mode=benchmark --set app.device=cpu \
  --set paths.database=data/database/benchmark.db --set paths.index=data/indexes/benchmark.faiss \
  --set audio.prefer_channel_separation=false --set audio.max_duration_seconds=25 \
  --set embedding.provider=redimnet2 --set embedding.model=b2 --set embedding.device=cpu \
  --set emotion.enabled=false --set emotion.device=cpu \
  --set search.backend=numpy --set search.metric=cosine --set search.on_mismatch=rebuild \
  --set enrollment.aggregation=centroid --set enrollment.min_total_speech_seconds=2.0 \
  --set benchmark.enabled=true \
  benchmark --manifest data/manifests/test.csv

# dotted sugar equivalent
speaker-recognition --config config/base.yaml --app.mode benchmark --app.device cpu \
  --paths.database data/database/benchmark.db --embedding.provider redimnet2 --search.backend numpy \
  benchmark --manifest data/manifests/test.csv

# API/dashboard via Makefile
make benchmark CONFIG=config/base.yaml
# prepare-dataset now needs explicit benchmark overrides:
python scripts/prepare_dataset.py data/source --config config/base.yaml \
  --set app.mode=benchmark --set embedding.provider=redimnet2 --set search.backend=numpy
```

### Benchmark Turkish (benchmark + 2 deltas)

```bash
speaker-recognition --config config/base.yaml \
  --set app.mode=benchmark --set app.device=cpu \
  --set paths.database=data/database/benchmark-turkish.db --set paths.index=data/indexes/benchmark-turkish.faiss \
  --set audio.prefer_channel_separation=false --set audio.max_duration_seconds=25 \
  --set embedding.provider=redimnet2 --set embedding.model=b2 --set embedding.device=cpu \
  --set emotion.enabled=false --set emotion.device=cpu \
  --set search.backend=numpy --set search.metric=cosine --set search.on_mismatch=rebuild \
  --set enrollment.aggregation=centroid --set enrollment.min_total_speech_seconds=3.0 \
  --set benchmark.enabled=true \
  benchmark --manifest data/manifests/turkish.csv
```

### Demo (deterministic fake providers, for tests)

`config/demo.yaml` swaps VAD, diarization, embedding and emotion for their
deterministic fake providers, so the whole pipeline runs without any model
weights or optional runtimes. It also sets `api.inference_executor: inline` so
every analysis runs in-process — deterministic tests stay fast and hermetic,
without spawning child processes; production profiles (base/application-*) keep
the default `subprocess` isolation. The provider values accept `fake` in validation
only; the settings page deliberately no longer lists them — the demo profile is
the supported way to get a fake run.

The profile pins the weight-free operational switches too: `app.device=cpu`, the
NumPy search backend (`cosine`, `on_mismatch=rebuild`), relaxed audio/enrollment
gates for short demo files, and the `data/database/demo.db` /
`data/indexes/demo.faiss` catalog so a demo run never touches the production one.
That makes it a one-liner — `make run-demo` (UI) or:

```bash
speaker-recognition --config config/demo.yaml identify sample.wav

SPEAKER_CONFIG=config/demo.yaml \
  python -m sa_app.cli.main identify sample.wav
```

### Full (diarization, CUDA, STT-ready)

```bash
speaker-recognition --config config/base.yaml \
  --set app.mode=full --set app.device=cuda \
  --set audio.channel_mode=auto \
  --set diarization.enabled=true \
  --set embedding.device=cuda \
  --set emotion.model=emotion2vec_plus_large --set emotion.device=cuda \
  diarize call.wav

speaker-recognition --config config/base.yaml \
  --set app.mode=full --set app.device=cuda --set audio.channel_mode=auto \
  --set diarization.enabled=true process call.wav
```

### ReDimNet2 Windows (CPU, numpy)

```bash
speaker-recognition --config config/base.yaml \
  --set app.device=cpu --set audio.channel_mode=auto \
  --set embedding.provider=redimnet2 --set embedding.model=b2 --set embedding.device=cpu \
  --set emotion.device=cpu --set search.backend=numpy --set benchmark.models=redimnet2_b2 \
  identify sample.wav
```

### SER Benchmark

```bash
speaker-recognition --config config/base.yaml \
  --set app.mode=emotion --set app.device=cpu \
  --set paths.database=data/database/ser-benchmark.db --set paths.index=data/indexes/ser-benchmark.faiss \
  --set audio.prefer_channel_separation=false --set vad.enabled=false \
  --set embedding.provider=fake --set embedding.model=deterministic --set embedding.device=cpu --set embedding.min_segment_seconds=0.1 \
  --set emotion.device=cpu --set emotion.min_speech_seconds=0.5 \
  --set search.enabled=false --set search.backend=numpy --set search.metric=cosine --set search.on_mismatch=rebuild \
  --set identification.enabled=false \
  --set enrollment.aggregation=centroid --set enrollment.min_total_speech_seconds=0.1 \
  --set benchmark.enabled=true --set benchmark.warmup_runs=1 --set benchmark.test_runs=1 --set benchmark.models=emotion2vec_plus_base \
  ser-benchmark --manifest data/manifests/ser.csv
```

### Docker (unchanged file, env relocation)

```bash
docker run --rm -p 8000:8000 -v "$PWD/models:/models" -v "$PWD/data:/data" speaker-recognition-poc
# inside image: SPEAKER_CONFIG=/app/config/application-docker.yaml (paths via SPEAKER_DATA_DIR/MODEL_DIR)
```

### GUI persistence

`POST /v1/config/save` → `.gui-local.json` (gitignored). Next `uvicorn` without `SPEAKER_CONFIG`
loads `.gui-local.json` → `base.yaml`. To ignore UI state: `rm .gui-local.json` or
`SPEAKER_CONFIG=config/base.yaml uvicorn sa_app.api.app:app`.

## Makefile targets

```makefile
CONFIG ?= config/base.yaml
run: SPEAKER_CONFIG=$(CONFIG) python -m uvicorn sa_app.api.app:app --host 0.0.0.0 --port 8000
benchmark: python -m sa_app.cli.main --config $(CONFIG) benchmark --manifest data/manifests/test.csv
rebuild-index: python scripts/rebuild_index.py --config $(CONFIG)
# with overrides:
# make benchmark CONFIG="config/base.yaml --set app.mode=benchmark --set search.backend=numpy"  # or split via EXTRA_ARGS
```

For complex overrides prefer a shell alias / `scripts/` wrapper:

```bash
# scripts/benchmark.sh
exec python -m sa_app.cli.main --config config/base.yaml \
  --set app.mode=benchmark --set search.backend=numpy --set search.metric=cosine \
  benchmark --manifest data/manifests/test.csv "$@"
```

## `embedding.model` ve sağlayıcı snapshot'ları

`embedding.model` artık **her** sağlayıcıya ulaşır. Önceden yalnız ReDimNet2 bu değeri
kullanırken CAM++ ve ECAPA kendi snapshot'larını sabit kodluyor, yani yazılan değer sessizce
yok sayılıyordu. Karşılığı gelen klasör `scripts/download_models.py` ile indirilen snapshot'tır:

| Sağlayıcı | `embedding.model` | Snapshot klasörü | `model_key` |
|---|---|---|---|
| `redimnet2` | `b2` (vb. varyant) | torch hub önbelleği | `redimnet2_b2` |
| `campplus` | `3dspeaker_16k` (varsayılan) | `campplus/iic-speech_campplus_sv_zh-cn_16k-common` | `campplus_3dspeaker_16k` |
| `ecapa` | `speechbrain_voxceleb` (varsayılan) | `ecapa/speechbrain-spkrec-ecapa-voxceleb` | `ecapa_speechbrain_voxceleb` |

`config/base.yaml` ve daha önce kaydedilmiş yerel ayarlar `model: campplus_cn_common` ve ham
snapshot klasör adını da taşıyor olabilir; ikisi de aynı modeli gösterdiği için **varsayılan
varyanta çözülür** ve kurulum kırılmaz. Bilinmeyen bir değer sessizce yok sayılmaz: geçerli
değerleri ve `python scripts/download_models.py <sağlayıcı>` komutunu söyleyen bir hata verir.

`model_key` varyant adından türetildiği için iki farklı snapshot aynı anahtarı paylaşamaz;
kullanıcılar arasında saklı profiller bu nedenle geçersizleşmez.

## Enrollment profilleme modu ve sub-center ayarları

`enrollment.aggregation` üç değer alır (Pydantic + `config/base.yaml` varsayılanı, Ayarlar
ekranında seçim listesi):

```yaml
enrollment:
  aggregation: sub_center        # centroid | multi_reference | sub_center
  max_sub_centers: 3             # 1–8, konuşmacı başına üst sınır
  sub_center_split_threshold: 0.15  # cosine uzaklığı (0–1); bölüm çapı altında bölme durur
```

`aggregation=multi_reference` ve `sub_center` referans embeddinglerini saklar; `centroid`
yalnız konuşma süresi ağırlıklı tek centroidi tutar. `sub_center` modu aktif referanslardan en
fazla `max_sub_centers` adet deterministik alt merkez üretir ve bunları arama indeksine katar.
Mod değişiklikleri servis başlangıcında algılanır: sub_center için eksik alt merkezler yeniden
üretilir (`ensure_profile_sub_centers`), diğer modlara dönüşte saklanan alt merkezler temizlenir
ve FAISS indeks `profile_mode` uyuşmazlığında otomatik yeniden kurulur. Geçersiz seçimler
(`centroid` + limit dışı alt merkez parametreleri) Pydantic validation'da reddedilir; API
yanıtları aktif `aggregation` ve parametreleri döndürür.

## Yinelenen konuşmacı tespiti ve birleştirme ayarları

Kütüphane → Katalog sekmesindeki "Yinelenenleri bul…" aracının eşikleri `speaker_management` bölümünde
ayarlanır (Ayarlar → Operasyon → Konuşmacı yönetimi):

```yaml
speaker_management:
  dedup_enabled: true              # kopya tespitini açar/kapar
  duplicate_score_threshold: 0.95   # üzerindeki çiftler otomatik birleştirme grubu (0–1)
  suggestion_score_threshold: 0.80  # bu ile duplicate eşiği arası manuel öneri (0–1)
  dedup_metric: auto               # auto | cosine | l2 | hamming | hybrid
  dedup_top_k: 20                  # kişi başına taranan en yakın aday sayısı
```

`duplicate_score_threshold` en az `suggestion_score_threshold` olmalıdır. Tarama mevcut arama
backend'ini (dolayısıyla aynı `search.metric` ölçeğini) kullanır; skorlar ham benzerliktir,
calibrasyon kapalıyken olasılık değildir.

## Karar kayıtları (config tasarımı)

- **Harici merge bağımlılığı — reddedildi:** `deepmerge` önerisi kabul edilmedi. Config
  merge'inin tek belirleyici kuralı "mapping'leri özyinelemeli birleştir, liste dahil diğer her
  değeri değiştir"dir; yerel uygulama küçük, tipli ve cycle-testlidir ve projeye özgü politikayı
  yine de gerektirecek davranış için ekstra runtime bağımlılığı eklemez.
- **Kamuya açık profil dosyalarının kaldırılması — reddedildi:** Mevcut profil yolları CLI
  örnekleri, script'ler, testler, Docker ve kullanıcı otomasyonunda referanslıdır. Silmek veya
  örtük bir ortam anahtarına geçmek kırıcı ve daha az tekrarlanabilir bir arayüz olur; profiller
  küçük hiyerarşik override'lar olarak korunur, Türkçe benchmark ortak benchmark profilini
  genişletir.
- **Profil dizin taşıması — ertelendi:** Mevcut `config/application-*.yaml` adları kararlı
  kalır; içerikleri önerilen base-plus-overrides modelini uygular. Bir sonraki major sürüm
  deprecation penceresiyle `profiles/` altına taşıyabilir; tek başına dizin düzeni şu an
  belgelenmiş yolları kırmayı gerekçelendirmez.

## Migration notes (1.0 breaking)

* `config/application.yaml`, `application-benchmark*.yaml`, `application-demo.yaml`,
  `application-full.yaml`, `application-redimnet2-windows.yaml`, `application-ser-benchmark.yaml`,
  `application-gui.yaml` removed. Replace with the override sets above.
* `.gitignore` now ignores `.gui-local.json` instead of `config/application-gui.yaml`.
* `SPEAKER_CONFIG` default is now `config/base.yaml` (plus `.gui-local.json` if present).
