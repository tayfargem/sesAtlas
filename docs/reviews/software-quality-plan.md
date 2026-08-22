# Yazılım kalitesi incelemesi ve iyileştirme planı

Tarih: 2026-08-22
Kapsam: veri kaynağı ortaklaştırması, GUI ayar/benchmark akışları, servis yaşam döngüsü ve testler.

## Sonuç

Mevcut PoC katman sınırları anlaşılırdır: model adaptörleri fabrikalarla ayrılmış, domain
sonuçları dataclass modellerinde tutulmuş, SQLite katalog revision ile arama indeksi bağlanmış ve
gerçek model bağımlılıkları lazy-load edilmiştir. Son veri kaynağı geliştirmesi doğru yönde olsa da
`api/app.py` artık orkestrasyon, registry, import ve benchmark politikalarını aynı modülde taşır.
Üretimleşme öncesindeki ana ihtiyaç yeni özellik değil, uygulama servislerini ayırmaktır.

## Bu incelemede giderilen hatalar

- Registry ekleme/güncelleme/silme işlemleri `RLock` ile kayıp güncellemeye karşı korundu.
- Aynı fiziksel veri kaynağı yolunun birden çok kez kaydedilmesi reddedildi.
- Kaynak benchmark'ı için üretilen geçici manifest, doğrulama/model oluşturma hatalarında da
  temizlenecek biçimde ortak yürütme fonksiyonundan ayrıldı.
- Kayıtlı ses yollarında kök dışına çıkış ve desteklenmeyen uzantı doğrulaması merkezileştirildi.
- Klasör seçimi ayrı, görünür directory input üzerinden çalıştırıldı.
- Uyumlu SQLite profilinin aktif kataloğa aktarımı uçtan uca entegrasyon testiyle doğrulandı.

## Öncelikli plan

### P1 — servis yaşam döngüsü ve eşzamanlı istek güvenliği

`ServiceState.apply`, yeni servis ağacını kurduktan sonra eski repository bağlantısını hemen
kapatır. Uzun süren bir istek eski servisi kullanıyorsa yarış oluşabilir. Servis nesnelerine
request-scope lease/reference count eklenmeli; eski nesne yalnız aktif kullanıcı sayısı sıfıra
indiğinde kapatılmalıdır. Config dosyası yazımı ve servis swap'i de iki aşamalı işlem sonucu ile
raporlanmalıdır.

### P1 — API orkestrasyonunu bölme

`api/app.py` içindeki benchmark config override, veri kaynağı importu ve ses kaynağı çözümleme
ayrı `application/` servislerine taşınmalıdır: `BenchmarkApplicationService`,
`DataSourceApplicationService`, `ConfigurationApplicationService`. FastAPI route'ları yalnız
girdi doğrulama ve response mapping yapmalıdır.

### P1 — biyometrik veri yönetişimi

Yerel yol erişimi, audit olayı, retention/hard-delete ve encryption-at-rest politikaları yoktur.
Uygulama localhost dışına açılmadan önce authentication, role kontrolü, izinli kaynak kökleri ve
embedding silme doğrulaması eklenmelidir.

### P2 — registry dayanıklılığı

Bozuk JSON şu anda boş katalog gibi ele alınır. Sessiz veri kaybı görünümü yerine schema-version,
Pydantic kayıt modeli, bozuk dosyanın `.corrupt` yedeği ve açık health uyarısı eklenmelidir.
Birden çok worker hedeflenirse JSON yerine SQLite registry kullanılmalıdır.

### P2 — SQLite kaynak aktarım semantiği

Mevcut import uyumlu centroid profili kopyalar; reference embeddingleri ve kalite geçmişini
taşımaz. UI bunu “profil aktarımı” olarak adlandırmalıdır. Tam taşıma gerekiyorsa transaction
içinde speaker/profile/reference/sample tabloları model ve checksum doğrulamasıyla aktarılmalıdır.

### P2 — arka plan işler ve iptal

Benchmark ve büyük toplu enrollment senkron istek olarak çalışır. Job tablosu, progress endpoint,
iptal ve kalıcı hata raporu eklenmelidir. Model başına tek worker sınırı GPU bellek taşmasını
önlemelidir.

### P3 — test ve gözlemlenebilirlik

- Registry eşzamanlı yazma testi ve bozuk JSON testi.
- Kaynak DB importunda uyumsuz model ve bozuk vektör entegrasyon testleri.
- Benchmark geçici dosya cleanup hata testi.
- Playwright erişilebilirlik/keyboard ve responsive görsel regression testi.
- Request ID ile benchmark/enrollment job ID korelasyonu ve yapılandırılmış audit logu.

## Kabul ölçütleri

P1 maddeleri tamamlandığında aktif istek sırasında config swap testi bağlantı hatası üretmemeli,
route katmanının model/runtime oluşturma bilgisi taşımadığı kod incelemesiyle doğrulanmalı ve
yerel yol endpointleri izinli kök dışını reddetmelidir.
