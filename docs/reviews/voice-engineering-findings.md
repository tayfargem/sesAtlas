# Ses mühendisliği incelemesi — uygulama özeti

Tarih: 2026-08-22. Kapsam: audio/VAD, diarization, speaker embedding, enrollment/matching ve
akustik duygu. Açık deney risklerinin ve doğrulama matrisinin güncel yeri
[../benchmark-and-datasets.md](../benchmark-and-datasets.md); genel açık iş kaydı
[../known-limitations.md](../known-limitations.md).

## Düzeltilen mantık çatışmaları

- **Centroid ayarı:** `enrollment.aggregation` artık gerçekten uygulanır. Centroid modu yalnız
  ağırlıklı kişi profilini tutar, önceki referansları temizler ve indeksi yeniden kurar.
  Multi-reference davranışı değişmedi.
- **Overlap anahtarı:** `diarization.overlap_detection` sağlayıcı sonucunu artık değiştirir.
  Kapalıyken atomik aralıklar toplam çerçeve süresi en yüksek konuşmacıya atanır; source
  separation değildir.
- **Stereo koruması:** `auto + prefer_channel_separation` sessiz veya mutlak korelasyonu
  `0.95` üzeri kanal çiftini iki konuşmacı saymaz; gerçek iki-kanal için `split_channels`
  açık kullanıcı override'ıdır.
- **Klasör benchmark'ı:** `SMOKE_ONLY` ve veri sızıntısı uyarısıyla döner; bilimsel rapor için
  manifest/session split gerekir.

## Açık deney riskleri (özet)

Domain kalibrasyonu, klasör benchmark sızıntısı, stereo eşik ölçümü, zengin kalite ölçüsü,
pencere limiti/örnekleme, SimHash Hamming (Hybrid) katkısı, SER zaman semantiği/frame-level
birleştirme, resampling öncesi/sonrası clipping ve `app.device` fallback davranışı gerçek veri
matrisiyle ölçülmeden varsayılan davranışa alınmadı.
