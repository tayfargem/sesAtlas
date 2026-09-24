# Bilinen sınırlar ve açık teknik borç

Bu dosya, uygulamanın **hâlâ geçerli** açık teknik borcunu ve sınırlarını bağlamıyla birlikte
tek yerde toplar. Çalıştırılacak görevlerin güncel listesi kök dizindeki `todo.list`'tir;
tamamlanan bulguların tarihçesi için git geçmişi esastır, uygulama ayrıntıları için kod ve
modül dokümanları geçerlidir.

Durum doğrulaması: 0.23.1 çalışma ağacı (2026-09-24).

## Güvenlik ve veri yönetişimi

- Kimlik doğrulama, rate limit ve CORS yoktur; Docker imajı `0.0.0.0` adresine bağlanır.
  Uygulama güvenilmeyen ağa doğrudan açılmamalı; reverse proxy veya özel ağ sınırında
  çalıştırılmalıdır (README güvenlik notu).
- `api.allow_local_file_dialog` masaüstü kullanım kolaylığı için varsayılan `true` gelir;
  güvenilmeyen kurulumlarda kapatılmalıdır. Yerel yol erişimi `api.allowed_data_roots`
  (varsayılan `data/`) beyaz listesiyle sınırlıdır.
- Retention/hard-delete politikası, audit olayı ve encryption-at-rest yoktur; embedding
  silme doğrulaması eklenmemiştir.
- SQLite kaynak aktarımı yalnız aktif modele ait uyumlu centroid profillerini kopyalar;
  reference embedding ve kalite geçmişini taşımaz. Bu, "profil kopyası/aktarımı" olarak
  etiketlenmelidir (semantik için `docs/architecture.md`). Tam aktarım, transaction içinde
  speaker/profile/reference/sample tablolarının model ve checksum doğrulamasıyla
  kopyalanmasını gerektirir.

## Mimari ve eşzamanlılık

- `api/app.py` (~2050 satır) yaklaşık 40 closure route, `ServiceState`, serileştirme ve
  benchmark orkestrasyonunu tek dosyada tutar; `api/routers/` yalnız `ui.py` içerir.
  Benchmark/DataSource/Configuration uygulama servislerine bölünmesi bekliyor.
- Veri kaynağı registry'si süreç içi `RLock` kullanır; çok worker güvenliği için SQLite'a
  taşınmalıdır.
- `JobManager` tek slotlu ve yoklamalıdır; job tablosu, iptal ve kalıcı hata raporu yoktur.
  Ağır işler hâlâ senkron istek olarak çalışır.

## Arama ve eşleştirme

- FAISS'ta approximate indeks yoktur: float taraf `IndexFlatIP`, ikili taraf
  `IndexBinaryFlat`. ~100 bin+ referanslı kataloglar için `IndexIVFFlat`/`IndexHNSW` ve
  `IndexBinaryIVF` (yapılandırılabilir `nlist`/`nprobe`) gerekir; `FaissConfig.index_type`
  şu an yalnız `flat_ip` alır.
- `matching._simhash_cache` modül seviyesi `dict`'tir ve `threading.Lock` koruması yoktur;
  API çok iş parçacıklı ortamında yarış riski taşır.
- Random SimHash yerine öğrenilmiş ikili kodlar (triplet loss / product quantization),
  hybrid/evidence ağırlıklarının validation verisiyle otomatik ayarı (optuna /
  scikit-optimize) ve reference/centroid evidence için öğrenilmiş non-linear birleştirme
  (logistic/MLP) değerlendirilmeli.
- Referans kalitesi ağırlığına `vad_activity_ratio`/`snr` gibi sinyaller eklenebilir;
  sigmoid kalibrasyonu metrik başına ayrıştırılabilir. Top-m indeks cache'i ve
  `hybrid_retrieval_score` eksik-ortalama varsayılanı küçük iyileştirmelerdir.

## Çağrı merkezi (takip)

- Robot/IVR seslerinin ön bilgi olarak kaydı: rezerve profil + `ROBOT` etiketi.
- `analysis_window_seconds` önerisinin (120–180 sn) gerçek çağrı kayıtlarıyla doğrulanması.
- Transfer/sayıcı tespiti için ayrı ses analiz modülü.

## Konfigürasyon

- Mevcut `config/application-*.yaml` adları kararlı kalır (base-plus-overrides modeli).
  Profillerin `profiles/` altına taşınması bir sonraki major sürüm için deprecation
  penceresiyle düşünülür; yalnızca dizin düzeni belgelenmiş yolları kırmayı gerekçelendirmez.

## Taşınabilirlik ve bakım

- `scripts/make_telephone_variant.py` Python 3.13'te kaldırılan `audioop` modülünü kullanır;
  proje sözleşmesi `<3.13`. 3.13 desteği, bit düzeyinde G.711 referans vektörleriyle birlikte
  ele alınmalıdır.
- Sağlayıcı listeleri üç yerde kopyalanır: `scripts/install_project.py::MODEL_NAMES`,
  `scripts/download_models.py::DEFAULT_REVISIONS` ve argparse seçenekleri; ortak katalog
  refactor'u bekliyor.
- `docs/assets/mermaid-diagram.svg` hiçbir dosyada referans verilmez ve içeriği eskidir;
  silinmeli veya tüketicisi belgelenmelidir.

## Test ve gözlemlenebilirlik

- Registry eşzamanlı yazma ve bozuk JSON testleri.
- Uyumsuz model ve bozuk vektör içe aktarma entegrasyon testleri.
- Benchmark geçici dosya temizleme hata testi.
- Playwright erişilebilirlik/keyboard ve responsive görsel regresyon testi.
- Request ID ile benchmark/enrollment job ID korelasyonu ve yapılandırılmış audit logu.

## Araştırma ve deney (gerçek veri gerektirir)

Domain kalibrasyonu, klasör benchmark veri sızıntısı, stereo eşik ölçümü, zengin kalite
ölçüsü, pencere örnekleme, Hybrid ablation ve SER frame-level birleştirme varsayılan
davranışa alınmadı. Ayrıntılı risk listesi ve önerilen doğrulama matrisi:
[docs/benchmark-and-datasets.md](benchmark-and-datasets.md).