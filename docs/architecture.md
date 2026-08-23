# Mimari ve işlem hattı

## Tasarım hedefi

Uygulama tek Python sürecinde çalışan, sağlayıcıları yapılandırmayla değiştirilebilen bir
PoC'tur. REST API, web arayüzü, CLI ve benchmark aynı servis fabrikasını ve aynı domain
modellerini kullanır. Model adaptörleri ihtiyaç edilene kadar import edilmez.

## Katmanlar

1. `config/`: YAML yükleme ve Pydantic doğrulaması.
2. `domain/`: Ses, segment, aday ve sonuç veri modelleri.
3. `audio/`: Dosya okuma, süre sınırı, resampling ve kanal kararı.
4. `vad/`: Konuşma zaman aralıkları.
5. `diarization/`: Bir kayıttaki geçici konuşmacı segmentleri.
6. `embedding/`: Dalga biçiminden konuşmacı vektörü.
7. `enrollment/` ve `persistence/`: Referans doğrulama, centroid ve SQLite profilleri.
8. `search/` ve `identification/`: En yakın adaylar ile açık-küme kararı.
9. `pipeline/`: Bütün aşamaları sıralayan uygulama servisi.
10. `emotion/`: Pencere bazlı akustik duygu ve türetilmiş sentiment analizi.
11. `data_sources.py`: Yerel klasör/SQLite kaynak kataloğu, envanter ve güvenli dosya çözümleme.
12. `api/`, `cli/`, `benchmark/`: Dış kullanım yüzeyleri.

## Servis oluşturma

`pipeline/factory.py::create_services` şu bağımlılıkları oluşturur:

```text
ApplicationConfig
 ├─ AudioPreprocessor
 ├─ SpeakerRepository (SQLite)
 ├─ SpeakerEmbedder (ReDimNet2 / CAM++ / ECAPA / fake)
 ├─ SpeakerSearchBackend (NumPy / FAISS)
 ├─ VoiceActivityDetector (Silero / pass-through)
 ├─ SpeakerDiarizer (sherpa-onnx / fake / single-speaker)
 ├─ SpeakerIdentifier + SpeakerVerifier
 ├─ SpeakerPipeline
 ├─ EmotionAnalysisService (Emotion2Vec+ / fake, isteğe bağlı)
 └─ EnrollmentService
```

Web ayar ekranındaki **Uygula** işlemi yeni servis ağacını önce tamamen oluşturur. Başarılı
olursa eski servisle atomik olarak yer değiştirir; oluşturma başarısızsa çalışan servis korunur.

## Ortak veri kaynağı akışı

`DataSourceRegistry`, uygulama veritabanından ayrı bir kontrol düzlemi olarak
`data/data-sources.json` içinde yalnız kaynak kimliği, türü, yolu, etkinlik durumu ve özet
istatistikleri tutar. Ses dosyalarını kopyalamaz. Etkin klasör kaynakları üç tüketiciye açılır:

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

SER etkinse aynı ön işleme/VAD/kanal kararı kullanılarak ayrıca 10 saniyelik kayan duygu
pencereleri üretilir. Mono diarization etiketleri veya stereo kanal etiketleri duygu track'lerine
korunarak aktarılır. Bu kol konuşmacı embeddingi ve kimlik kararından bağımsızdır.

## Bilinçli kapsam sınırları

- Tek Uvicorn worker ve süreç içi `RLock`; dağıtık kilit yoktur.
- Model ağırlıkları çalışma imajına veya Git deposuna gömülmez.
- Authentication ve encryption-at-rest PoC kapsamı dışındadır.
- Embedding bir biyometrik veridir; ham ses saklanmasa bile hassas kabul edilmelidir.
- Transcription varsayılan olarak kapalıdır; STT sağlayıcısı seçilirse ayrı servis kolunda çalışır.
- Veri kaynağı yolları yerel dosya sistemi yetkisidir; API internete açık çalıştırılmamalıdır.

## Genişletme noktaları

Yeni sağlayıcılar `SpeakerEmbedder`, `VoiceActivityDetector`, `SpeakerDiarizer` veya
`SpeakerSearchBackend` ABC'lerinden birini uygulayıp ilgili fabrikaya eklenir. Pipeline bu
değişiklikten etkilenmez.
