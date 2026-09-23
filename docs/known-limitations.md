# Bilinen sınırlar ve açık teknik borç

Bu dosya, `docs/reviews/` altındaki inceleme notlarından çıkarılan **hâlâ geçerli** açık
işleri tek yerde toplar. Tamamlanan bulgular ilgili inceleme dosyasında kısa özet olarak
durur; uygulama ayrıntıları için kod ve modül dokümanları esastır.

Durum doğrulaması: 0.13.2 çalışma ağacı (2026-09-23).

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
[docs/benchmark-and-datasets.md](benchmark-and-datasets.md) ve
[docs/reviews/voice-engineering-findings.md](reviews/voice-engineering-findings.md).
