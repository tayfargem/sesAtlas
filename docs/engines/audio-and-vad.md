# Ses işleme ve VAD

## İç ses biçimi

`audio/loader.py`, libsndfile tabanlı `soundfile` ile dosyayı okur ve şu sözleşmeyi üretir:

- `float32`, değer aralığı `[-1, 1]`
- kanal-öncelikli şekil: `[channels, samples]`
- sonlu olmayan değerler ve boş ses reddedilir
- kaynak örnekleme oranı korunarak `AudioData` oluşturulur

Preprocessor önce ön eleme kurallarını uygular. `min_file_duration_seconds` ve
`min_file_size_bytes` eşiklerinden birinin altındaki dosyalar `skip_policy`'e göre atlanır
(`skip` → `AudioSkippedError`, `error` → `InvalidAudioError`). Ardından — açık bir analiz
penceresi yoksa — süre politikası uygulanır: `reject` uzun dosyayı hata ile durdurur;
`truncate` yalnız orijinal zaman çizgisinin başından keser. `analysis_window_origin` değeri
`head`/`tail` iken açık pencere süre kısıtının önüne geçer: kaydın yalnız ilk/son
`analysis_window_seconds` kadarlık bölümü korunur ve uzun dosya reddedilmek yerine kuyruğundan
işlenir (çağrı merkezi profilinde çağrı başındaki robotu elemek için kuyruk kullanılır). Bu
pencere resampling'den önce uygulanır. Son olarak `scipy.signal.resample_poly` ile hedef
örnekleme oranına, varsayılan olarak 16 kHz'e geçilir.

Bu ön eleme, süre politikası ve analiz penceresi yalnızca **konuşmacı kaydında**
(`enrollment` kapsamı) uygulanır; tek dosya kimliklendirme/doğrulama, duygu analizi ve
benchmark, `AudioPreprocessor.preprocess(..., scope="inference")` ile bu kuralların hiçbirini
uygulamaz ve dosyanın tamamını işler. Kayıt sırasında kurala takılan bir dosya kaydı
durdurmaz: dosya `EnrollmentResult.warnings` listesine bir uyarı olarak eklenir ve atlanır.
Kanal kararı (`channel_mode`, `prefer_channel_separation`, `mono_merge`, `energy_select`,
`merge_window_seconds`) her iki kapsamda da ortaktır.

`enrollment.hard_filtering` etkinleştirildiğinde kayıt öncesi kurallar tek anahtarla sertleşir:
süresi `enrollment.hard_filter_min_seconds` (varsayılan 120 sn) altındaki kayıtlar atlanır ve
kalan her kaydın yalnız son `enrollment.hard_filter_tail_seconds` (varsayılan 60 sn) bölümü
işlenir. Böylece telefon çağrılarının başındaki telesekreter/robot anonsları elenir ve gerçek
insan sesi hedeflenir (bkz. `enrollment-and-persistence.md`).

## Kanal kararı

| `channel_mode` | Davranış |
|---|---|
| `mono` | Tüm kanallar `mono_merge` yöntemine göre birleştirilir (`mean` örnek bazlı ortalama; `energy_select` her `merge_window_seconds` penceresinde daha parlak kanalı seçer). |
| `split_channels` | Her kanal bağımsız `AudioStream` olur. |
| `auto` | Tam iki kanal ve `prefer_channel_separation=true` ise kanalları ayırır; aksi halde mono yapar. |

`energy_select` birleştirmede kanallardan biri sessiz/kesintili olsa bile diğerinin konuşması
korunur; çapraz konuşma (crosstalk) kanal ayrımına güvenmeden tek akışta kalır.

Stereo ayrımı yapıldığında diarization atlanır; kanal zaten fiziksel bir konuşmacı ayrımı olarak
kabul edilir. Enrollment, embed, identify ve verify tek akış beklediği için çok kanallı sonuçta
kullanıcı mono seçmeli veya `/v1/process` kullanmalıdır.

## VAD ne yapar?

Voice Activity Detection, her mono akışta **konuşma var/yok** kararı verir ve
`SpeechSegment(start_seconds, end_seconds)` listesi üretir. VAD konuşmacının kim olduğunu veya
kaç kişi olduğunu söylemez. Sessizlik ve uzun gürültülerin embedding centroidini bozmasını ve
gereksiz model hesaplamasını azaltır.

## Mevcut yöntem: Silero VAD ONNX

`vad/silero_vad.py`, resmi `silero-vad` paketini `onnx=True` ile yükler. Pipeline daha önce
sesi 16 kHz'e dönüştürdüğü için modelin beklediği örnekleme oranı sağlanır. Resmi proje 8 ve
16 kHz sesleri destekler; bu uygulamanın standart yolu 16 kHz'tir.

Yapılandırma etkileri:

- `threshold`: Konuşma olasılığı eşiği. Yükselince yanlış pozitifler azalabilir, kısık veya
  gürültülü konuşma kaybedilebilir.
- `min_speech_duration_ms`: Çok kısa aktiviteleri konuşma saymaz.
- `min_silence_duration_ms`: Yakın konuşma parçalarının ayrılması için gereken sessizlik.
- `enabled=false`: `PassThroughVad` tüm akışı tek konuşma segmenti kabul eder.

Kaynak: [Silero VAD resmi deposu](https://github.com/snakers4/silero-vad)

## Otomatik VAD dayanıklılığı

Varsayılan `vad.robustness` politikası VAD öncesinde yalnız karar için kullanılan bir kopyada
ses seviyesini inceler. Peak, toplam RMS, 20 ms frame RMS'in %95 yüzdeliği ve clipping oranı
ölçülür. Frame seviyesi `-23 dBFS` altındaysa en fazla `+20 dB` gain uygulanır; sonuç `-1 dBFS`
tavanıyla sınırlandırılır. Embedding akışı değiştirilmez.

İlk çağrı boş dönerse ve kayıt sessiz değilse Silero sırasıyla `0.40` ve `0.30` eşiklerinde tekrar
denenir. Bu, VAD bypass değildir: kayıt yine minimum konuşma süresi koşulunu sağlamalıdır. Frame
seviyesi `-60 dBFS` altındaki gerçek sessizlikte geri deneme yapılmaz.

Boş sonuçlar 422 yanıtında `diagnostics` altında peak/RMS, clipping, uygulanan gain, denenen
eşikler, deneme sayısı, segment sayısı ve neden koduyla döner; aynı bilgi request-id ile loglanır.
Silero için VAD örnekleme oranı yalnız 8 veya 16 kHz olabilir.

`audio.channel_mode=auto`, yalnız kuvvetli **pozitif** korelasyonlu stereo kanalları mono yapar.
Ters-fazlı kanallar ayrı işlenir; böylece mono downmix kaynaklı faz iptali önlenir.

## Diarization ile ilişkisi

Diarization açıkken VAD parçaları birleştirilmez. Sherpa-ONNX orijinal zaman tutarlı dalga
biçimini işler; çıkan diarization segmentleri VAD konuşma aralıklarıyla kesiştirilir. Böylece
clustering zaman çizelgesi korunurken konuşma dışı sonuçlar filtrelenir.

## Alternatifler

| Alternatif | Güçlü yanı | Zayıf yanı / ne zaman seçilir |
|---|---|---|
| WebRTC VAD | Çok hafif, gerçek zamanlı ve telefon sesi için pratik | Sabit frame kuralları ve agresiflik seviyeleri; müzik/gürültüde neural VAD kadar esnek olmayabilir |
| Enerji/RMS eşiği | Bağımlılıksız ve açıklanabilir | Gürültü değişince kırılgan; üretim için ancak kontrollü ortamda |
| pyannote.audio VAD | Diarization ekosistemiyle yakın entegrasyon | Daha ağır çalışma ortamı ve model erişim koşulları |
| NVIDIA MarbleNet | Küçük 1D separable-convolution VAD, NeMo diarization ile uyumlu | NeMo bağımlılığı bu CPU PoC için ağır olabilir |
| TEN VAD / benzeri ONNX VAD | Düşük gecikmeli alternatif runtime | Yeni model için Türkçe/telefon/gürültü kalibrasyonu yeniden yapılmalı |

MarbleNet için [NVIDIA NeMo model dokümantasyonu](https://docs.nvidia.com/nemo/speech/nightly/asr/speech_classification/models.html),
pyannote yaklaşımı için [pyannote.audio makalesi](https://arxiv.org/abs/1911.01255) incelenebilir.

## Kalibrasyon önerisi

VAD eşiği speaker-recognition threshold'undan bağımsızdır. Temiz stüdyo, telefon, uzak mikrofon
ve gürültülü ortam kümelerinde şu değerler ayrı ölçülmelidir:

- kaç saniye gerçek konuşma kaybedildiği
- konuşma dışı sesin ne kadarının kabul edildiği
- embedding/identification sonucuna net etkisi
- gerçek zaman katsayısı ve CPU maliyeti
