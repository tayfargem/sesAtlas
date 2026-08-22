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

## Uygulama durumu (2026-08-23)

- Servis swap'i request-scope lease/reference count ile güvenli hale getirildi. Eski repository,
  son aktif lease bırakılana kadar açık kalır. Config apply/save sonuçları runtime ve dosya
  aşamalarını ayrı raporlar; dosya hazırlanamazsa servis swap'i yapılmaz.
- Registry artık `schemaVersion=1` ve Pydantic kayıt şeması kullanır. Geçersiz katalog zaman
  damgalı `.corrupt` dosyasına taşınır ve `/health` uyarısı üretir. Legacy liste biçimi okunur ve
  bir sonraki yazımda sürümlü biçime yükseltilir.
- Klasör benchmark'ı yanıtta `SMOKE_ONLY` olarak işaretlenir ve bağımsız session/recording split
  gereksinimini kullanıcıya bildirir.
- SQLite işlem adı arayüz ve belgelerde "profil aktarımı" olarak korunmalıdır; tam reference/sample
  aktarımı yapılmış gibi sunulmaz.

## Kalan üretim planı

### Tamamlandı — servis yaşam döngüsü ve eşzamanlı istek güvenliği

`ServiceState` lease sayacı ve ertelenmiş kapatma uygular. HTTP request middleware her isteği tek
servis snapshot'ına bağlar. Swap ve config dosyası aşamaları API sonucunda ayrı gösterilir.

### P1 — API orkestrasyonunu bölme

`api/app.py` içindeki benchmark config override, veri kaynağı importu ve ses kaynağı çözümleme
ayrı `application/` servislerine taşınmalıdır: `BenchmarkApplicationService`,
`DataSourceApplicationService`, `ConfigurationApplicationService`. FastAPI route'ları yalnız
girdi doğrulama ve response mapping yapmalıdır.

### P1 — biyometrik veri yönetişimi

Yerel yol erişimi, audit olayı, retention/hard-delete ve encryption-at-rest politikaları yoktur.
Uygulama localhost dışına açılmadan önce authentication, role kontrolü, izinli kaynak kökleri ve
embedding silme doğrulaması eklenmelidir.

### Tamamlandı — registry dayanıklılığı

Schema-version, Pydantic kayıt modeli, `.corrupt` karantinası ve health uyarısı eklendi. Birden çok
worker hedeflenirse süreç içi `RLock` yeterli olmayacağından registry yine SQLite'a taşınmalıdır.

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

## Kalan kabul ölçütleri

Aktif lease sırasında config swap testi bağlantının erken kapanmadığını doğrular. Üretim açılımı
için route orkestrasyonunun uygulama servislerine taşınması ve izinli kök/auth politikalarının
deployment profiliyle zorunlu kılınması halen gereklidir.
