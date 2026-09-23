# Yazılım kalitesi incelemesi — uygulama özeti

Tarih: 2026-08-22. Kapsam: veri kaynağı ortaklaştırması, GUI ayar/benchmark akışları, servis
yaşam döngüsü ve testler. Açık işlerin güncel tek kaynağı
[../known-limitations.md](../known-limitations.md).

## Tamamlanan iyileştirmeler

- Registry ekleme/güncelleme/silme işlemleri `RLock` ile yarış durumuna karşı korundu; aynı
  fiziksel kaynak yolu ikinci kez kaydedilemez.
- Servis swap'i request-scope lease/reference count ile güvenli hale getirildi; config
  apply/save sonuçları runtime ve dosya aşamalarını ayrı raporlar.
- Registry `schemaVersion=1` ve Pydantic kayıt şeması kullanır; geçersiz katalog zaman
  damgalı `.corrupt` dosyasına taşınır ve `/health` uyarısı üretir.
- Klasör benchmark'ı yanıtta `SMOKE_ONLY` ve veri sızıntısı uyarısıyla döner.
- Geçici benchmark manifesti doğrulama/model oluşturma hatalarında da temizlenir.

## Kalan plan (özet)

- **P1 — API orkestrasyonunu bölme:** benchmark config override, veri kaynağı importu ve ses
  kaynağı çözümleme `application/` servislerine taşınmalı.
- **P1 — Biyometrik veri yönetişimi:** auth, rol kontrolü, izinli kaynak kökleri (kısmen
  eklendi), embedding silme doğrulaması, retention ve encryption-at-rest.
- **P2 — Registry ölçekleme:** çok worker hedeflenirse süreç içi `RLock` yerine SQLite.
- **P2 — SQLite aktarım semantiği:** yalnız centroid profili kopyalanır; UI "profil aktarımı"
  olarak adlandırmalı, tam taşıma transaction gerektirir.
- **P2 — Arka plan işleri:** job tablosu, progress endpoint, iptal ve kalıcı hata raporu.
- **P3 — Test ve gözlemlenebilirlik:** eşzamanlı/bozuk registry, uyumsuz model içe aktarma,
  benchmark cleanup, Playwright a11y, request-ID ↔ job ID audit logu.

Ayrıntı ve durum takibi: [../known-limitations.md](../known-limitations.md).
