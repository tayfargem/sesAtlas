# Diarization ve çoklu konuşmacı

## Amaç

Diarization, bir kaydı zamansal olarak homojen speaker parçalarına ayırır ve “kim ne zaman
konuştu?” sorusunun **kayıt içi** kısmını yanıtlar. `SPEAKER_00` gibi etiketler gerçek kimlik
değildir. Gerçek external ID ancak her geçici speaker centroidi kayıtlı profillerde arandıktan
sonra oluşur.

## Mevcut sherpa-onnx hattı

`SherpaOnnxDiarizer` şu iki modeli kullanır:

1. pyannote segmentation 3.0 ONNX: speaker aktivitesi ve segmentasyon.
2. 3D-Speaker ERes2Net ONNX: clustering için speaker embedding.

Sherpa-ONNX offline diarization; segmentation, embedding extractor ve fast clustering
bileşenlerini tek config altında çalıştırır. Resmi API:
[sherpa-onnx Offline Speaker Diarization](https://k2-fsa.github.io/sherpa/onnx/c-api/html/speaker_diarization.html).

Uygulama `min_duration_on=0.3`, `min_duration_off=0.5` ve YAML'daki clustering threshold ile
çalışır.

## Konuşmacı sayısı

- `expected_speakers` verilirse doğrudan `num_clusters` olur.
- Verilmezse `num_clusters=-1` ve threshold tabanlı clustering çalışır.
- İlk sonuçtaki speaker sayısı `min_speakers` altındaysa minimum cluster sayısıyla bir kez daha
  çalışır.
- `max_speakers` üstündeyse maksimum cluster sayısıyla bir kez daha çalışır.

Bu sınırlar kalite garantisi değil, iş alanı bilgisini clustering'e yansıtan guardrail'lerdir.

## Uzun kayıt tavanı

`diarization.max_stream_seconds` (varsayılan `0` = sınırsız) tek bir akışın diarization'a
girebileceği en uzun süreyi belirler. Tüm dosyada çalışan sherpa offline diarization en ağır
yerel adım olduğundan, bu tavan aşılan bir akış diarization atlayıp VAD konuşma aralıklarıyla
(akış etiketi altında) segmentlenir; işlem kırılmaz, sonuca
`processing.warnings` içinde bir not eklenir. Özellikle sabit diskten okunan uzun GSM kayıtları
için değerlidir.

## VAD ve zaman çizgisi

Diarizer tam mono dalga biçimini alır. VAD açıksa diarization sonucu daha sonra VAD konuşma
aralıklarıyla kesiştirilir. Bu sıra, VAD segmentlerini birleştirip orijinal zaman koordinatını
bozmayı önler.

## Overlap

`overlap_detection=true` sherpa'nın çakışan segmentlerini korur. Kapalıysa pipeline segment
sınırlarından atomik aralıklar üretir ve her aralığı:

1. toplam çevre konuşma süresi en uzun etikete,
2. eşitlikte alfabetik/stabil speaker etiketine

atar. Bu deterministiktir fakat gerçek overlap bilgisini kaybettirir.

## Stereo kanal ayrımı

`channel_mode=auto`, tam iki kanal ve `prefer_channel_separation=true` olduğunda her kanalı ayrı
speaker stream olarak işler ve diarization'ı atlar. Ayrı mikrofon/telefon taraflarının kanallara
doğru yazıldığı kayıtlarda bu yöntem clustering'den daha güvenilirdir. Karışık stereo müzik veya
aynı ortam mikrofonlarında bu varsayım geçersiz olabilir.

Çağrı merkezi kayıtları için önerilen yol bunun tersidir: `config/application-callcenter.yaml`
kanal ayrımını kapatır (`channel_mode: mono`, `prefer_channel_separation: false`), stereo'yu
pencere bazlı enerji seçimiyle (`mono_merge: energy_select`) tek akışa indirir ve konuşmacıları
`min_speakers: 2`, `max_speakers: 6` ile diyarlamaya bırakır. Böylece kanalların transfer
sırasında yer değiştirmesi veya bir kanalda birden çok kişinin (ör. robot + operatör) konuşması
kimlik kararını bozmaz.

## Alternatifler

| Alternatif | Yaklaşım | Ne zaman düşünülür? |
|---|---|---|
| pyannote.audio pipeline | Segmentation + embedding + clustering, zengin hazır pipeline | GPU, Hugging Face erişim koşulları ve domain kalibrasyonu kabul edilebiliyorsa |
| NVIDIA NeMo MSDD | MarbleNet VAD + TitaNet + Multi-Scale Diarization Decoder | Kısa dönüşlerin önemli olduğu, GPU/NeMo ortamı bulunan sistemler |
| 3D-Speaker diarization recipe | VAD, segmentation, embedding, clustering ve opsiyonel overlap | ModelScope ekosistemiyle uçtan uca standardizasyon istenirse |
| EEND / EEND-EDA | Konuşmacı aktivitelerini neural end-to-end tahmin | Overlap yoğun toplantılar; eğitim ve inference maliyeti daha yüksek |
| Spectral/AHC clustering | Speaker embeddinglerini klasik kümeleme | Bileşenleri ayrı ayarlamak ve açıklanabilir clustering gerektiğinde |

3D-Speaker resmi deposu diarization hattının VAD, segmentasyon, embedding, clustering ve
opsiyonel overlap bileşenlerinden oluştuğunu açıklar:
[modelscope/3D-Speaker](https://github.com/modelscope/3D-Speaker).

## Ölçüm

RTTM ground truth varsa DER; speaker confusion, missed speech ve false alarm bileşenleriyle
ölçülmelidir. Identification doğruluğu yüksek olsa bile diarization sınırları hatalı olabilir;
iki metrik ayrı raporlanmalıdır.
