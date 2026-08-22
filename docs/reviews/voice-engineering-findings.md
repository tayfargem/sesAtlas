# Ses mühendisliği inceleme bulguları

Tarih: 2026-08-22
Kapsam: audio/VAD, diarization, speaker embedding, enrollment/matching ve akustik duygu.

## Mevcut sinyal akışı

Ses `soundfile` ile kanal-öncelikli float32 yüklenir; süre politikası kaynak örnekleme oranında
uygulanır, sonra polyphase resampling ile 16 kHz'e çevrilir. `mono` kanalları ortalar,
`split_channels` fiziksel kanalları bağımsız akış kabul eder. VAD segmentleri embedding için
3 saniyelik, 1.5 saniye adımlı pencerelere çevrilir; en fazla altı pencere zaman çizgisine eşit
dağıtılarak seçilir. Pencere centroidi süre ağırlıklı ve L2-normalizedır.

Multi-reference enrollment her kayıt için centroid/kalite ölçüsü saklar; aktif referanslar kalite
ve embedding çeşitliliğiyle seçilir. Arama önce centroid/reference aday havuzu üretir, sonra sorgu
pencerelerini reference Top-M ve kişi centroidiyle skorlar. Cosine `[-1,1]`, L2 benzerliği,
Hamming ve Hybrid `[0,1]` uzayındadır; her metrik kendi threshold profilini kullanır.

SER, VAD konuşma parçalarını pencere içinde birleştirip Emotion2Vec'e verir; pencere skorları
konuşma süresiyle ağırlıklı özetlenir. Sentiment, akustik duygu sınıflarının kaba gruplamasıdır;
metin sentiment'i veya klinik çıkarım değildir.

## Bu incelemede düzeltilen mantık çatışmaları

### Centroid ayarı uygulanmıyordu

`enrollment.aggregation` UI/config içinde seçilebilir olmasına rağmen servis daima
multi-reference yolunu çalıştırıyordu. Centroid modu artık yalnız ağırlıklı kişi profilini tutuyor,
önceki reference kayıtlarını temizliyor ve indeksi yeniden kuruyor. Multi-reference davranışı
değişmedi. Verification, reference bulunmayan centroid-only profilde kişi centroidini sentetik
tek referans olarak kullanıyor.

### Overlap anahtarı etkisizdi

`diarization.overlap_detection` sağlayıcı sonucunu değiştirmiyordu. Açıkken overlap korunuyor;
kapalıyken atomik zaman aralıkları toplam çevre süresi en yüksek konuşmacıya, eşitlikte stabil
etikete atanıyor. Bu, source separation değildir; tek etiketli downstream sözleşmeyi sağlar.

## Uygulama durumu (2026-08-23)

- `auto + prefer_channel_separation` artık sessiz kanalı veya mutlak korelasyonu `0.95` ve üzeri
  olan stereo çifti iki konuşmacı saymaz; mono akışa düşürür. Gerçek iki-kanal kullanımında
  `split_channels` açık kullanıcı override'ı olarak korunur.
- Kayıtlı klasörden üretilen benchmark sonucu `SMOKE_ONLY` ve veri sızıntısı uyarısıyla döner.
  Bilimsel rapor için manifest/session split gereksinimi değişmemiştir.
- Domain kalibrasyonu, yeni kalite ölçüleri, pencere seçimi, Hybrid ablation ve SER frame-level
  birleştirme değişiklikleri gerçek veri matrisi olmadan varsayılan davranışa alınmadı. Bunlar
  aşağıdaki doğrulama matrisiyle ölçülmesi gereken deney işleridir.

## Açık deney riskleri ve öneriler

### Yüksek öncelik

1. **Domain kalibrasyonu:** Cosine/L2/Hamming/Hybrid eşikleri model ve veri domainine göre
   kalibre edilmelidir. Türkçe telefon, uzak mikrofon, codec ve gürültü için ayrı same/different
   trial kümeleri ve hedef FAR raporu gerekir.
2. **Klasör benchmark sızıntısı:** Aynı klasör hem enrollment hem test için kullanılırsa sonuç
   işlevsel smoke testidir, model kalitesi değildir. Bilimsel rapor ayrı recording/session split ve
   enrollment dışı unknown kişiler içeren manifestten üretilmelidir.
3. **Stereo varsayımı (koruma eklendi):** Enerji/korelasyon koruması bariz kopya ve crosstalk
   çiftlerini mono yapar. Eşik gerçek dual-channel veriyle ayrıca ölçülmeli; açık kullanıcı seçimi
   `split_channels` ile yapılır.

### Orta öncelik

4. **Kalite skoru:** Mevcut kalite yalnız süre, VAD aktivite oranı ve clipping kullanır. SNR,
   reverberation, codec bozulması ve embedding uncertainty ölçülmez. Yeni kalite ölçüsü yalnız
   downstream EER etkisi doğrulanırsa seçim ağırlığına alınmalıdır.
5. **Pencere limiti:** Uzun konuşmada altı eşit zamanlı pencere cihaz/session çeşitliliğini tam
   temsil etmeyebilir. Enrollment ve query için ayrı limitler, speech-uniform sampling ve kalite
   tabakalı seçim benchmark edilmelidir.
6. **SimHash Hamming:** Random-projection Hamming öğrenilmiş binary embedding veya biyometrik
   güvenlik özelliği değildir. Hybrid katkısı her model/domain için ablation ile ölçülmeli; cosine
   baseline'ı geçmiyorsa varsayılan kapatılmalıdır.
7. **SER zaman semantiği:** Ayrık VAD parçalarının konkatenasyonu prosodik sürekliliği değiştirir;
   overlap eden pencereler aynı konuşmayı özette birden fazla ağırlıklandırır. Gerçek zaman ağırlığı
   isteniyorsa frame-level birleşim yapılmalıdır.

### Düşük öncelik

8. Resampling sonrası peak/clipping ölçümü kaynak clipping ile aynı değildir; kalite raporunda
   pre-resample ve post-resample değerleri ayrılabilir.
9. `app.device` genel tercih olarak sunulsa da embedding/SER cihazları kendi alanlarından seçilir;
   UI bu alanı fallback yapmalı veya etkisiz genel alan kaldırılmalıdır.
10. Centroid-only SQLite aktarımı reference çeşitliliğini taşımaz; sonuç “profil kopyası” olarak
    etiketlenmelidir.

## Önerilen doğrulama matrisi

| Eksen | En az alt kümeler | Ana metrik |
|---|---|---|
| Kanal | mono, gerçek dual-channel, crosstalk | false split / identity accuracy |
| Codec | PCM16, G.711 A/μ-law, Opus | EER, target FAR threshold |
| Gürültü | temiz, 10 dB, 0 dB | EER, no-speech rate |
| Süre | 1, 3, 10, 30 sn konuşma | EER, latency/RTF |
| Session | aynı cihaz, farklı cihaz/gün | EER |
| Unknown | benzer cinsiyet/dil + farklı domain | FAR, unknown rejection |
| SER | temiz/telefon/gürültü, overlap | macro-F1, calibration error |

Matris speaker-disjoint calibration/test bölünmesiyle çalıştırılmalı; threshold final testten
öğrenilmemelidir.
