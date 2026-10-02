# Bilinen sınırlar ve açık teknik borç

Bu dosya, uygulamanın **hâlâ geçerli** açık teknik borcunu ve sınırlarını bağlamıyla birlikte
tek yerde toplar. Tamamlanmamış işlerin listesi `docs/plans/TODO.md`'dedir, üzerine
alınmış olan kök dizindeki `todo.list`'tir; tamamlanan bulguların tarihçesi için git geçmişi
esastır, uygulama ayrıntıları için kod ve modül dokümanları geçerlidir.

Durum doğrulaması: 0.57.0 çalışma ağacı (2026-09-26); `api/app.py` satır ve rota
sayıları 0.82.0'de yeniden doğrulandı.

## Güvenlik ve veri yönetişimi

- `api.auth_required`, `api.rate_limit_requests` ve `api.cors_origins` ile API
  güvenlik kontrolleri yapılandırılabilir; varsayılan demo profilinde bunlar kapalıdır.
  Tarayıcı session-cookie kimlik doğrulaması ve rol zorunluluğu henüz yoktur.
  Docker imajı `0.0.0.0` adresine bağlanabildiğinden uygulama güvenilmeyen ağa
  doğrudan açılmamalı; reverse proxy veya özel ağ sınırında çalıştırılmalıdır.
- `api.allow_local_file_dialog` masaüstü kullanım kolaylığı için varsayılan `true` gelir;
  güvenilmeyen kurulumlarda kapatılmalıdır. Yerel yol erişimi `api.allowed_data_roots`
  (varsayılan `data/`) beyaz listesiyle sınırlıdır.
- Retention/hard-delete politikası ve encryption-at-rest yoktur; request audit
  kaydı ile konuşmacı silme doğrulaması vardır, ancak biyometrik veri saklama
  politikası ve işlemler arası hukuki/operasyonel yönetişüm eklenmelidir.
- SQLite kaynak aktarımı yalnız aktif modele ait uyumlu centroid profillerini kopyalar;
  reference embedding ve kalite geçmişini taşımaz. Bu, "profil kopyası/aktarımı" olarak
  etiketlenmelidir (semantik için `docs/architecture/architecture.md`). Tam aktarım, transaction içinde
  speaker/profile/reference/sample tablolarının model ve checksum doğrulamasıyla
  kopyalanmasını gerektirir.

## Mimari ve eşzamanlılık

- `api/app.py` (2.373 satır) 66 closure route, `ServiceState`, serileştirme ve
  benchmark orkestrasyonunun bir bölümünü tek dosyada tutar; yeni operatör sunumu
  `api/routers/ui.py`, Jinja şablonları ve ortak `api/workflows.py` yardımcılarına
  ayrıldı. Kalan JSON rotalarını router'lara bölme planı
  `docs/plans/api-router-split.md`'dedir. Benchmark/DataSource/Configuration uygulama
  servislerine bölünmesi daha ileri bir bakım işidir.
- Veri kaynağı registry'si SQLite kontrol düzlemi ve süreç içi `RLock` kullanır; bu
  güvenlik ve eşzamanlılık sınırı çok worker dağıtımında yeniden değerlendirilmelidir.
- `JobManager` tek slotlu kalıcı `JobStore` ile çalışır; ilerleme, duraklatma/devam,
  iptal ve terminal hata/sonuç snapshot'ları vardır. UI işleri `BackgroundTasks` ile
  başlatılır; dış kuyruk, restart sonrası worker claim mekanizması ve dağıtık
  kilit yoktur. Ağır JSON API işleri hâlâ senkron istek olarak çalışır.

## Arama ve eşleştirme

- Random SimHash yerine öğrenilmiş ikili kodlar (triplet loss / product quantization),
  hybrid/evidence ağırlıklarının validation verisiyle otomatik ayarı (optuna /
  scikit-optimize) ve reference/centroid evidence için öğrenilmiş non-linear birleştirme
  (logistic/MLP) değerlendirilmeli.
## Çağrı merkezi (takip)

- `analysis_window_seconds` önerisinin (120–180 sn) gerçek çağrı kayıtlarıyla doğrulanması.
- Transfer/sayıcı tespiti için ayrı ses analiz modülü.

## Konfigürasyon

- Mevcut `config/application-*.yaml` adları kararlı kalır (base-plus-overrides modeli).
  Profillerin `profiles/` altına taşınması bir sonraki major sürüm için deprecation
  penceresiyle düşünülür; yalnızca dizin düzeni belgelenmiş yolları kırmayı gerekçelendirmez.

## Taşınabilirlik ve bakım

## Test ve gözlemlenebilirlik

- Uyumsuz model ve bozuk vektör içe aktarma entegrasyon testleri eklendi.
- Benchmark geçici dosya temizleme hata testi eklendi.
- Playwright responsive kabuk, legacy redirect ve kaynak → kayıt → analiz akışı
  smoke testleri eklendi.
- Request ID ile benchmark/enrollment job ID korelasyonu ve yapılandırılmış audit logu eklendi.

## Araştırma ve deney (gerçek veri gerektirir)

Domain kalibrasyonu, klasör benchmark veri sızıntısı, stereo eşik ölçümü, zengin kalite
ölçüsü, pencere örnekleme, Hybrid ablation ve SER frame-level birleştirme varsayılan
davranışa alınmadı. Ayrıntılı risk listesi ve önerilen doğrulama matrisi:
[docs/operations/benchmark-and-datasets.md](benchmark-and-datasets.md).