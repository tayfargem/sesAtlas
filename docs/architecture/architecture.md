# Mimari ve işlem hattı

## Tasarım hedefi

Uygulama tek Python sürecinde çalışan, sağlayıcıları yapılandırmayla değiştirilebilen bir
operasyon/geliştirme sürümüdür. REST API, web arayüzü, CLI ve benchmark aynı servis
fabrikasını ve aynı domain modellerini kullanır. Model adaptörleri ihtiyaç edilene kadar
import edilmez.

## Katmanlar

Uygulama `sa_*` paketlerine ayrıştırılmıştır: her paket tek bir sorumluluk taşır ve bağımlılık
yönü tek yönlüdür. Sınırlar `tests/unit/test_architecture_boundaries.py` ile makine tarafından
doğrulanır:

```text
sa_app   →  sa_core  +  sa_speaker  +  sa_stt  +  sa_emotion  +  sa_tts
sa_speaker / sa_stt / sa_emotion / sa_tts  →  sa_core
sa_core  →  (başka hiçbir sa_* paketi yoktur)
```

| Paket                 | Sahibi                                                                                                                                                                                                                                            | Durum                                |
| --------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------ |
| `sa_core`             | Ortak ilkeller: `audio` (okuma, süre sınırı, resampling, kanal kararı, G.711), `vad` (konuşma aralıkları), `diarization` (geçici konuşmacı segmentleri), `utils`, `exceptions`, `types`, `config` (paths/audio/vad/diarization/logging bölümleri) | Taşındı                              |
| `sa_app` | Host/denetim katmanı: `api/` (FastAPI + router'lar), `ui/` (Jinja şablonları ve statik varlıklar), `cli/`, `benchmark/`, `application/`, `orchestration/` (`create_services`), `config/` (`assembly.py` + `loader.py`), `streaming/` (telefoni/IVR), `data_sources.py`, `resources.py`, `versions.py`, `_assets/` | Taşındı |
| `sa_speaker`          | Konuşmacı motoru: `embedding`, `search`, `matching`, `calibration`, `identification`, `enrollment`, `persistence`, sonuç tipleri (`types.py`), yapılandırma bölümleri (`config.py`) ve `speaker_engine.py` içindeki `SpeakerEngine` cephe sınıfı  | Taşındı                              |
| `sa_stt`              | Konuşmadan metne: motor ABC'si, sağlayıcı adaptörleri, artifact yazan servis, `stt` yapılandırma bölümü                                                                                                                                           | Taşındı                              |
| `sa_emotion`          | Akustik duygu ve sentiment: motor ABC'si, Emotion2Vec/fake analizörler, pencere servisi, sonuç tipleri (`types.py`), `emotion` yapılandırma bölümü                                                                                                | Taşındı                              |
| `sa_tts` | Konuşma sentezi: yalnız `TTSConfig` bölümü ve paket dokümanı; uygulama `docs/plans/tts.md` kapsamında sonraki fazda | Yer tutucu (kapsam sınırı testi zaten geçerli) |

Aşağıdaki sıralama katmanları ve bugünkü hedef paketlerini birlikte anlatır:

1. `config/`: YAML yükleme ve Pydantic doğrulaması. Bölüm bölüm sahibindedir: `sa_core.config.models` (paylaşılan), `sa_speaker.config`, `sa_emotion.config`, `sa_stt.config`; `sa_app/config/assembly.py` hepsini `ApplicationConfig` içinde birleştirir, `sa_app/config/loader.py` YAML'ı okur.
2. `domain/`: Ses, segment, aday ve sonuç veri modelleri (`sa_core/types` + `sa_speaker/types` + `sa_emotion/types`).
3. `audio/`: Dosya okuma, süre sınırı, resampling ve kanal kararı (`sa_core/audio`).
4. `vad/`: Konuşma zaman aralıkları (`sa_core/vad`).
5. `diarization/`: Bir kayıttaki geçici konuşmacı segmentleri (`sa_core/diarization`).
6. `embedding/`: Dalga biçiminden konuşmacı vektörü (`sa_speaker`).
7. `enrollment/` ve `persistence/`: Referans doğrulama, centroid ve SQLite profilleri (`sa_speaker`).
8. `search/` ve `identification.py`: En yakın adaylar ile açık-küme kararı (`sa_speaker`).
9. `pipeline.py`: Host bileşim kökü (`sa_app/orchestration/services.py`). Uçtan uca işleme (`process`, `diarize`, `verify`, `identify`, `embed`) `sa_speaker.speaker_engine.SpeakerEngine` içindedir; `create_services` yalnızca motorun üstüne emotion ve konuşmadan metne ekler.
10. `emotion/`: Pencere bazlı akustik duygu ve türetilmiş sentiment analizi (`sa_emotion`); VAD/diarization isteğe bağlı enjekte edilen iş ortaklarıdır, backend seçimi `sa_app.orchestration`'a aittir.
11. `data_sources.py` (`sa_app`): Yerel klasör/SQLite kaynak kataloğu, envanter ve güvenli dosya çözümleme.
12. `api/` (REST + FastAPI web arayüzü), `ui/` (Jinja şablonları, statik varlıklar ve geçişteki eski sayfa varlıkları), `cli/`, `benchmark/` (`sa_app`): Dış kullanım yüzeyleri.

`sa_app.streaming.live_stream` (telefoni/IVR kare işleyicisi) `sa_core` içinde kalamaz: hem
konuşmacı işlem hattını hem duygu servisini sürdürdüğü için host katmanına aittir. `sa_core`
başka hiçbir `sa_*` paketini içe aktarmaz.

## Yerleşim ve birleştirme kararları

Kaynak yerleşimi 0.13.1'de sadeleştirildi: `pipeline.py` ve `identification.py` tek kök modül
oldu; web UI varlıkları `api/*_ui.py` yerine üst seviye `ui/` paketine taşındı; `vad`,
`diarization` ve `emotion` fabrikaları paket `__init__` içine alındı; `config/fingerprint.py`
`config.models` içine, `enrollment/aggregation.py` + `sub_centers.py` `enrollment/centroids.py`
içine birleştirildi; `management/dedup.py` `enrollment/` altına taşındı; `benchmark/metrics.py`
`runner.py` içine alındı. `config/loader.py` şema/yükleme ayrımı olarak ayrı kalır.

Operatör arayüzü artık `api/routers/ui.py` içinde FastAPI rotaları, `ui/templates/`
içinde Jinja şablonları ve `ui/static/` içinde CDN dışı paket varlıklarıyla
sunulur. Bu sunum katmanı `DataSourceRegistry`, `JobStore` ve `/v1/*` servislerini
yeniden yazmaz; kaynak listeleme gibi ortak davranış `api/source_inventory.py`
üzerinden paylaşılır. Eski Python string sayfaları, inline asset rotaları ve
legacy sunum modülleri 0.50.0'de kaldırıldı; eski URL'ler yalnızca yeni sayfalara
307 yönlendirme olarak korunur.

REST yüzeyi aynı düzene uyar: `/v1/*` rotaları `api/routers/` altındaki konu bazlı
router'larda (`analysis`, `enrollment`, `speakers`, `sources`, `system`, `stt`,
`playback`) tanımlanır ve her rota çalışma anı durumunu (`service_state`,
`job_manager`, `job_store`, `data_sources`, `playback`) `app.state` üzerinden
okur; router'lar bileşim kökündeki yerel değişkenlere kapanış oluşturmaz.
`api/app.py` yalnızca bileşim köküdür: `ServiceState`, middlewares, lifespan ve
`include_router` çağrıları. HTTP isteği başına açılan runtime kirası
`api/runtime.py` içindeki `request_lease` bağlam değişkeni üzerinden paylaşılır;
websocket gibi middleware'den geçmeyen bağlantılar kendi kirasını açar.

Aşağıdaki modüller **bilinçli olarak ayrı** tutulur; birbirinin kopyası değildir:

- `sa_app/api/playback.py`: sunucu tarafında yüklenen sesi kısa ömürlü token'la saklayan depo.
  `sa_app/ui/static/app.js`: native audio denetimlerini koruyan, isteğe bağlı dalga ve grafik
  geliştirmelerini yükleyen sunum katmanı.
- `sa_speaker/embedding/factory.py`: yapılandırmaya göre embedder üretir.
  `sa_speaker/embedding/registry.py`: yalnız statik köken (provenance) meta verisi tutar, ağır
  bağımlılık yüklemez.
- `sa_core/exceptions.py`: domain hata tipleri.
  `sa_app/api/exception_handlers.py`: bu tiplerin HTTP durum kodlarına eşlenmesi.
- `sa_speaker/search/factory.py` ve `sa_stt/factory.py`: sağlayıcı seçimi paket `__init__`
  yerine ayrı dosyada tutulur; gerçek backend sayısı artarsa genişletilir.
- `sa_app/orchestration/emotion_factory.py` ve `sa_app/orchestration/services.py`: somut
  backend seçimi ve host bileşimi. `sa_speaker/speaker_engine.py` motorun kendi bileşim
  köküdür; `sa_app` yalnızca onun üstüne emotion ve konuşmadan metne ekler.
- `src/speaker_recognition/`: ayrıştırma sırasında eski içe aktarma yollarını taşıyan geçici
  uyumluluk paketiydi; faz 7'de **silindi**. Artık `src/` altında yalnız `sa_*` paketleri var ve
  `tests/unit/test_architecture_boundaries.py` yeni bir üst düzey paketin eklenmesini
  reddederek bunu kalıcı kılar.

## Servis oluşturma

`sa_app.orchestration.create_services` şu bağımlılıkları oluşturur:

```text
ApplicationConfig
 ├─ AudioPreprocessor
 ├─ SpeakerRepository (SQLite)
 ├─ SpeakerEmbedder (ReDimNet2 / CAM++ / ECAPA / fake)
 ├─ SpeakerSearchBackend (NumPy / FAISS)
 ├─ VoiceActivityDetector (Silero / pass-through)
 ├─ SpeakerDiarizer (sherpa-onnx / fake / single-speaker)
 ├─ SpeakerIdentifier + SpeakerVerifier
 ├─ SpeakerEngine (`process`, `diarize`, `verify`, `identify`, `embed`)
 ├─ EmotionAnalysisService (Emotion2Vec+ / fake, isteğe bağlı)
 └─ EnrollmentService
```

Web ayar ekranındaki **Uygula** işlemi yeni servis ağacını önce tamamen oluşturur. Başarılı
olursa eski servisle atomik olarak yer değiştirir; oluşturma başarısızsa çalışan servis korunur.

## Inference izolasyonu (subprocess)

Analiz uçları (`/v1/identify`, `/v1/verify`, `/v1/process`, `/v1/diarize`, `/v1/emotion`,
`/v1/transcribe`, `/v1/embed` ve veri kaynağı `/process`) ağır yerel model kodunu
(native onnxruntime / sherpa-onnx / ctranslate2) **varsayılan olarak API sürecinde
çalıştırmaz**. `api.inference_executor=subprocess` olduğunda her analiz isteği şöyle akar:

1. API süreci yalnızca `data_sources` güvenlik doğrulaması, geçici yükleme ve `JobManager`
   sıralamasını yapar.
2. `SubprocessExecutor`, mevcut yapılandırmanın JSON anlık görüntüsünü ve istek parametrelerini
   bir request dosyasına yazar ve `sa_app.api.inference_worker` modülünü ayrı bir
   süreçte başlatır (`PYTHONPATH`, paketin fiziksel konumunu içerecek şekilde ayarlanır).
3. Alt süreç `create_services` ile kendi servis ağacını kurar, `run_operation` dağıtımını
   çalıştırır ve sonucu/hatayı bir çıktı JSON dosyasına yazar.
4. Ana süreç `api.inference_timeout_seconds` (varsayılan 600 sn) boyunca bekler ve sonucu eşler:
   - başarılı çıktı → yanıt; tanınan domain hataları → ilgili durum kodu (422/503);
   - sinyal/kötü çıkış → `503 INFERENCE_CRASH`; zaman aşımı → `504 INFERENCE_TIMEOUT`;
   - tüm hatalar yanıt `X-Request-ID` başlığıyla ilişkilendirilir.

Bir segfault veya CUDA abort yalnızca alt süreci öldürebilir; API worker'ı ayakta kalır ve
sonraki istekleri normal şekilde servis eder (`ERR_EMPTY_RESPONSE` senaryosunun kökü bu
izolasyonla kapanır). `api.inference_executor=inline` (testler ve çocuk süreç
başlatamayan ortamlar için demo profilinde aktif) tarihsel süreç-içi davranışı korur ve
`create_services` yerine mevcut `ServiceState` servis ağacını kullanır; iki mod aynı
`run_operation` dağıtımını paylaştığı için yanıtlar birebir aynıdır.

Bilinçli kapsam: eğitim (`/v1/enrollment`, toplu kayıt) ve canlı `WS /v1/stream` duygu kolları
gerçek zamanlı/küçük pencere işleri oldukları için süreç içinde kalır; takip konusudur.
Diarization'ı tüm dosyada sınırsız çalıştıran tek aşama olduğundan `diarization.max_stream_seconds`
ile tavanlanır (bkz. `docs/engines/diarization.md`).

## Kaynak bütçesi (thread)

`os.cpu_count()` konağın çekirdeğini raporlar; Docker `--cpus` / `--cpuset-cpus` sınırı yalnızca
cgroup kotası veya CPU affinity olarak görünür. `sa_app.resources` bu sinyallerden
çekirdek bütçesini tespit eder (cgroup v2 `cpu.max` → v1 `quota/period` → affinity → `cpu_count`),
bellek bütçesini MiB olarak raporlar ve çalıştırma komutuna makineye özgü `--workers`/thread
argümanı verme ihtiyacını ortadan kaldırır:

- `api/__init__.py` otomatik thread bütçesini (`detect_thread_budget`: konteyner çekirdeğinden
  `headroom` çıkarılmış değer) **NumPy/OpenBLAS yüklenmeden önce** `OMP_NUM_THREADS`,
  `OPENBLAS_NUM_THREADS`, `MKL_NUM_THREADS`, `NUMEXPR_NUM_THREADS` olarak dışa aktarır; mevcut
  işletimci ortam değerleri ezilmez.
- `api.thread_budget` (varsayılan `null`) açıkça verilirse her analiz alt sürecinin ortamında
  zorlanır (`SubprocessExecutor._child_env`); alt süreç varsayılan olarak ana sürecin uyguladığı
  bütçeyi miras alır.
- `/v1/version` yanıtındaki `resources` alanı `cpuBudget`, `memoryBudgetMb` ve `threadBudget`
  değerlerini raporlar.

Ağır iş tek yuvalı `JobManager` üzerinde serileştirildiği için tek süreç tuşları bozmaz; amaç
tek uvicorn süreci + bir inference alt sürecinin çekirdekleri paylaşırken API'nin yanıt vermeye
devam etmesidir.

## Ortak veri kaynağı akışı

`DataSourceRegistry`, uygulama veritabanından ayrı bir kontrol düzlemi olarak
`data/data-sources.db` içinde yalnız kaynak kimliği, türü, yolu, etkinlik durumu ve özet
istatistikleri tutar. Aynı dizindeki eski `data-sources.json` boş bir veritabanı açılışında
otomatik aktarılır (dosya `.migrated` olarak arşivlenir, bozuksa `.corrupt` olarak karantinaya
alınır). WAL modu ve `busy_timeout`, birden çok uvicorn çalışanının kayıt defterini eşzamanlı
paylaşmasını sağlar. Ses dosyalarını kopyalamaz. Etkin klasör kaynakları üç tüketiciye açılır:

1. Toplu enrollment, ilk klasör seviyesini `speaker_id` kabul ederek tüm/ilk N/seçili kişileri
   doğrudan işler.
2. Benchmark dashboard klasörden geçici manifest üretir; manifest koşu kaydına hash ve kapsam
   olarak yazıldıktan sonra silinir.
3. Tekil ses işlemleri registry kimliği + göreli yol kullanır. Sunucu çözümlediği yolun kayıtlı
   kökün dışına çıkmadığını ve desteklenen bir ses uzantısı taşıdığını doğrular.

SQLite kaynak aktarımı yalnız aktif embedding modeline ait uyumlu centroid profillerini içe
aktarır. Farklı `model_key` kayıtları dönüştürülmez ve `INCOMPATIBLE_MODEL` olarak raporlanır.
Bu aktarım ham referans sesini veya reference embedding geçmişini yeniden üretmez.

## `process` akışı

1. `soundfile` dosyayı `float32`, kanal-öncelikli `[channels, samples]` biçiminde okur.
2. Süre politikası uygulanır ve gerekirse `resample_poly` ile hedef örnekleme oranına çevrilir.
3. Kanal yapılandırması mono veya bağımsız akışlar üretir.
4. Her akışta VAD konuşma aralıklarını çıkarır.
5. Tek akış ve diarization açıksa sherpa-onnx geçici speaker segmentleri üretir.
6. Segmentler geçici speaker etiketine göre gruplanır.
7. Yeterince uzun her segment ayrı embed edilir.
8. Segment embeddingleri centroid olarak birleştirilip tekrar L2 normalize edilir.
9. Arama backend'i Top-K profili döndürür.
10. Threshold ve Top1–Top2 farkı MATCH/UNKNOWN kararını verir.
11. Aşama süreleri ve kararlar yapılandırılmış sonuç olarak döner.

SER etkinse aynı ön işleme/VAD/kanal kararı kullanılarak ayrıca 10 saniyelik kayan duygu pencereleri üretilir. Mono diarization etiketleri veya stereo kanal etiketleri duygu track'lerine korunarak aktarılır. Bu kol konuşmacı embeddingi ve kimlik kararından bağımsızdır.

## Bilinçli kapsam sınırları

- Tek Uvicorn worker ve süreç içi `RLock`; dağıtık kilit yoktur. Uvicorn varsayılan olarak tek
  süreç çalıştırır; yerel thread bütçeleri `resources` tespitiyle otomatik olduğundan komutta
  `--workers`/thread argümanı gerekmez (bkz. "Kaynak bütçesi").
- Model ağırlıkları çalışma imajına veya Git deposuna gömülmez.
- Mevcut bearer-token API doğrulaması ve temel API güvenlik kontrolleri kapsamdadır;
  tarayıcı session-cookie kimlik doğrulaması, rol zorunluluğu ve encryption-at-rest
  bu sunum göçünün sonraki aşamalarına bırakılmıştır.
- Embedding bir biyometrik veridir; ham ses saklanmasa bile hassas kabul edilmelidir.
- Transcription varsayılan olarak kapalıdır; STT sağlayıcısı seçilirse ayrı servis kolunda çalışır.
- Veri kaynağı yolları yerel dosya sistemi yetkisidir; API internete açık çalıştırılmamalıdır.

## Genişletme noktaları

Yeni sağlayıcılar `SpeakerEmbedder`, `VoiceActivityDetector`, `SpeakerDiarizer` veya `SpeakerSearchBackend` ABC'lerinden birini uygulayıp ilgili fabrikaya eklenir. Pipeline bu değişiklikten etkilenmez.
