# Benchmark, kalibrasyon ve veri setleri

## Çok-model benchmark nasıl çalışır?

`benchmark/comparison.py`, enrollment manifestini speaker ID'ye göre gruplar. Her model için:

1. Ana config'in derin kopyasını oluşturur.
2. Model sağlayıcısını seçer.
3. Geçici klasörde ayrı SQLite, FAISS ve enrollment yolu oluşturur.
4. Aynı referans dosyalarıyla profilleri baştan üretir.
5. Aynı test manifestini çalıştırır.
6. Geçici servisi kapatır ve sonraki modele geçer.

Uygulamanın gerçek veritabanı değişmez. Modeller farklı embedding uzayları kullandığından bu
izolasyon zorunludur.

## Raporlanan metrikler

- `top1Accuracy`: Bilinen testlerin doğru Top-1 oranı.
- `knownRecall`: Bilinen konuşmacının MATCH olarak doğru kabul oranı.
- `unknownRejectionRate`: Kayıt dışı örneklerin UNKNOWN olma oranı.
- `falseIdentificationRate`: Kayıt dışı örneklerin yanlış bir kimliğe atanma oranı.
- `processingErrors`: Kısa, sessiz veya geçersiz olduğu için sonuç üretmeyen dosya sayısı.
- `processingErrorRate`: Dosya bazlı işleme hatalarının toplam satırlara oranı.
- `p50/p95/p99`: Dosya başına gecikme yüzdelikleri.
- `RTF`: İşleme süresi / ses süresi; 1'in altı gerçek zamandan hızlıdır.
- `filesPerSecond`, `audioSecondsPerSecond`: Throughput.
- FAR/FRR/EER: Same/different verification trial skorlarından.

Accuracy tek başına yeterli değildir. Unknown oranı, enrollment/test speaker ayrımı, dosya
süresi ve threshold aynı raporda tutulmalıdır.

Her üst seviye benchmark çağrısı `benchmark.history_directory` altında tek bir atomik JSON kaydı
oluşturur. Kayıt; başlangıç/bitiş zamanı, toplam süre, test ve enrollment manifestlerinin mutlak
yolu/SHA-256 değeri/satır ve kolon kapsamı, kullanılan tam config ve ham raporu içerir.
`/ui/admin/benchmarks` bu kayıtları `GET /v1/benchmarks` üzerinden okuyarak doğruluk,
p95 gecikme, RTF, throughput ve hata oranlarını gösterir. Geçmiş tablosu her koşum için
model, dosya sayısı, Top-1 başarısı ve bilinmeyen reddi sütunlarını taşır; bir kayda
tıklamak `/ui/admin/benchmarks/{id}` detay sayfasını açar (skorlar, koşum ayarları,
veri kapsamı, konuşmacı bazlı sonuçlar, karışanlar, okunamayan dosyalar, ham rapor).
Aynı ekran, veri seti seçimi ve
metric/eşik/margin ayarlarıyla yeni bir benchmark koşumu başlatır; koşum arka plan iş kartı
olarak canlı ilerler ve bittiğinde geçmiş listesine yeni kayıt eklenir. Geçmiş tablosundan
kayıtlar silinebilir, çöp bölümüne taşınanlar geri alınabilir.

Etkin bir klasör veri kaynağı ayrıca benchmark geçmişi ekranında sentetik bir manifest
seçeneği olarak görünür.
İlk klasör seviyesi speaker ID, altındaki desteklenen sesler test örneği kabul edilir. Bu hızlı
akış yalnız `is_known=true` satırları üretir; dolayısıyla Top-1/known recall ve işleme sağlığını
ölçer, unknown rejection/FAR ölçmez. Açık-küme değerlendirmesi için açıkça unknown kayıtlar içeren
CSV manifest kullanılmalıdır.

Koşum kapsamını daraltmak için yeni "Kapsam" alanını kullanın: **Tam koşum** her kaydı
çalıştırır (varsayılan), **Filtreli örneklem** ise önce süre/boyut filtrelerini uygular,
sonra kalanlar arasından seçim yapar. Sınır türü seçilebilir: konuşmacı başına en fazla N
dosya, toplamda en fazla M dosya, veya toplanan ses toplamda N saniyeye ulaşınca dur.
Seçim stratejisi (en uzun, ortanca uzunlukta, ada göre ilk N) filtre sonrası sıralamayı
belirler; sıra, sınır türüne göre konuşmacılar arasında dengeli uygulanır. Aynı seçenekler
`configuration.scope` altında `POST /v1/benchmarks/run` ile de gönderilebilir.

## Tam VoxForge-Turkish CPU koşusu

845 satırlık tam koşuda elde edilen sonuçlar yalnız bu veri bölünmesi, threshold ve cihaz için
referanstır. 11 kısa/sessiz kayıt sonuç üretmedi; üç modelde de dosya hatası olarak sayıldı ve
benchmark kalan kayıtlarla devam etti.

| Model | Top-1 / known recall | Unknown rejection | False identification | İşleme hatası | Süre | p50 | Dosya/sn |
|---|---:|---:|---:|---:|---:|---:|---:|
| CAM++ | 0.9422 | 0.9412 | 0.0000 | 11 (%1.30) | 186.32 sn | 211.5 ms | 4.54 |
| ReDimNet2-B2 | 0.9081 | 0.9412 | 0.0000 | 11 (%1.30) | 281.22 sn | 320.4 ms | 3.00 |
| ECAPA | 0.7985 | 0.9412 | 0.0000 | 11 (%1.30) | 426.84 sn | 496.3 ms | 1.98 |

Bu koşuda CAM++ hem en yüksek bilinen konuşmacı doğruluğunu hem en yüksek throughput'u verdi.
Üç modelde yanlış tanımlama oranı sıfırdı. Unknown rejection değerinin 1.0 olmaması ve işleme
hataları ayrıca raporlandığı için başarı oranı tek başına okunmamalıdır. Sonuçlar genel model
üstünlüğü kanıtlamaz; threshold, speaker seçimi, ses uzunluğu ve CPU modeli sonucu değiştirebilir.

`reports/benchmark.csv` ve `reports/benchmark.json` yeniden üretilebilir çalışma çıktılarıdır ve
Git dışında kalır. Bu küçük özet ve artefakt üretme yöntemi kaynak dokümantasyonda tutulur.

## Manifest biçimleri

Git deposunda makineye özel mutlak yollar içeren gerçek manifestler tutulmaz. Şablonlar:

- `data/manifests/enrollment.example.csv`
- `data/manifests/test.example.csv`
- `data/manifests/trials.example.csv`

Gerçek CSV'ler `data/manifests/*.csv` kuralıyla Git dışında kalır. Paylaşılabilir deney için
manifest yolları repo köküne göre relative üretilmeli; ses dosyaları ayrıca yetkili depodan
sağlanmalıdır.

## Kullanılan veri setleri

### LibriSpeech `train-clean-5`

OpenSLR 31'deki küçük temiz İngilizce alt küme. Dizin yapısında speaker ID vardır ve speaker
recognition smoke/benchmark manifesti üretmeye uygundur. Metin okuma verisi olduğu için gerçek
telefon/çağrı merkezi koşullarını temsil etmez.

Kaynak: [OpenSLR 31](https://www.openslr.org/31/)

### VoxForge Turkish

Türkçe speaker klasörleri/oturum adları kullanılarak identification deneyi hazırlanmıştır.
`scripts/download_voxforge_turkish.py` arşiv URL'lerini ve SHA-256 değerlerini yerel
`download-manifest.json` dosyasına yazar. Konuşmacı adları kullanıcı takma adlarıdır; gerçek kimlik
olduğu varsayılmamalıdır. Lisans ve her oturumun dağıtım koşulları yeniden kontrol edilmelidir.

### Google FLEURS `tr_tr`

Türkçe ses, metin, örnek sayısı ve gender alanı sağlar; yayınlanan TSV şemasında doğrulanmış
`speaker_id` yoktur. Satır başındaki ID örnek kaydı ID'sidir; `192960` gibi değer ses örneği
sayısıdır, kişi kimliği değildir. Bu nedenle ASR/dil/audio robustness testi yapılabilir fakat
ground-truth speaker identification veya verification metriği üretilemez.

Kaynak revision ve arşiv hashleri [artifacts.md](../operations/artifacts.md) dosyasındadır.

## Dış veri klasörlerini bağlama

Makineye özel mutlak yollar ve repo dışına taşan yollar Git'e yazılmaz. Büyük ses veri setleri
repo içine girmez; her geliştirici kendi makinesinde aşağıdaki symlink'leri kurar (yol kendi
makinesine göre ayarlanır):

```bash
ln -s /kendi/yolu/ses_kayitlari data/ses_kayitlari
ln -s /kendi/yolu/Voxforge\ Turkish/voxforge_a48 data/voxforge_a48
```

- `data/ses_kayitlari` → çağrı/GSM kayıtlarının bulunduğu dış kök. Bu isim uygulama kodunda
  sabit bir yolda okunmaz; kullanıcı arayüzünde veri kaynağı olarak eklenir.
- `data/voxforge_a48` → VoxForge Turkish `a48` arşiv açılımı. `scripts/generate_speaker_manifest.py`
  varsayılan `--root data/voxforge_a48` ile çalışır.

İki isim de `.gitignore` içindedir; yeni bir makinede repo açıldığında bu symlink'ler yoktur,
eksik klasör kullanılmaya çalışıldığında anlaşılır biçimde bildirilir (örneğin manifest
üretici `Root does not exist` ile çıkar).

## Doğru veri bölünmesi

- Aynı ses dosyası enrollment ve testte bulunmamalı.
- Aynı konuşmacının farklı kayıtları kullanılmalı.
- Unknown konuşmacılar enrollment kataloğunda hiç bulunmamalı.
- Threshold calibration speaker'ları final test speaker'larından ayrılmalı.
- Aynı kitabın/cümlenin tekrarı gibi içerik sızıntıları kontrol edilmeli.
- Model kıyaslamasında dosya listesi ve karar parametreleri sabit tutulmalı.

## Kalibrasyon ve doğrulama matrisi

Cosine/L2/Hamming/Hybrid eşikleri model ve veri domainine göre kalibre edilmelidir. Türkçe
telefon, uzak mikrofon, codec ve gürültü için ayrı same/different trial kümeleri ve hedef FAR
raporu gerekir. Önerilen en az kapsam:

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
öğrenilmemelidir. Açık deney risklerinin tam listesi
[known-limitations.md](../operations/known-limitations.md) dosyasındadır.

## Dil ve domain

Speaker embeddingler metinden bağımsız olmaya çalışsa da tamamen dil/domain bağımsız değildir.
İngilizce VoxCeleb/LibriSpeech sonucunu Türkçe telefon sesine doğrudan genellememek gerekir.
Türkçe temiz kayıt, Türkçe telefon codec'i, uzak mikrofon ve gürültü alt kümeleri ayrı raporlanmalı.
