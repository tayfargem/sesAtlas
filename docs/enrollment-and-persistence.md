# Enrollment ve kalıcılık

## Enrollment doğrulaması

`EnrollmentService` her istek için:

1. En az bir ses dosyası bulunduğunu doğrular; sabit bir dosya sayısı şartı uygulamaz.
2. Her dosyayı ortak audio preprocessor'dan geçirir.
3. Tek stream şartını kontrol eder.
4. VAD ile her dosyadaki gerçek konuşma süresini hesaplar.
5. Toplam konuşmanın alt sınırı (`min_total_speech_seconds`) karşılanmalı; üst sınır
   (`max_total_speech_seconds`) aşılırsa yalnızca ilk `max_total_speech_seconds` kadar konuşma
   kullanılır (kayıt hatası yerine kısıtlama).
6. Konuşma segmentlerini ayrı embed eder.
7. Dosya adı, SHA-256 ve konuşma süresini metadata olarak kaydeder.

Varsayılan toplam konuşma aralığı 20–180 saniyedir. Tek bir dosya yeterli olabilir; birden fazla
dosya yüklenirse süreler toplanır. Sessizlik süre koşuluna dahil edilmez.

## Toplu enrollment

Toplu enrollment üç giriş biçimini destekler:

- Dizin: kökün hemen altındaki klasör adı `speaker_id`, klasör içindeki desteklenen sesler o
  konuşmacının referanslarıdır. Alt klasörler de taranır.
- CSV: zorunlu `speaker_id,path`, isteğe bağlı `display_name` sütunlarını kullanır. Göreli ses
  yolları CSV'nin bulunduğu dizine göre çözülür.
- Kayıtlı veri kaynağı: klasör veya uyumlu SQLite kaynağından tüm, ilk N ya da kullanıcı
  tarafından seçilen konuşmacıları sunucu tarafında işler; tarayıcıya yeniden yükleme gerekmez.

Aynı ses yolu iki farklı konuşmacıya atanamaz ve aynı konuşmacı için çelişkili `display_name`
değerleri manifest doğrulamasında reddedilir. Enrollment hataları kullanıcı bazında raporlanır;
bir kullanıcının hatası kalan kullanıcıların işlenmesini durdurmaz. JSON raporu toplam, başarılı
ve başarısız kullanıcı sayılarını ve her kullanıcıya ait sonucu içerir.

## GSM stereo klasör enrollment

GSM çağrı arşivleri telefon numarası adlı alt klasörler (örn. `05559112233`) ve bunların içindeki
stereo kayıtlardan oluşur. Kayıt dosyalarının adı yön etiketi taşır: `…_gelen_…`, `…_giden_…`
veya `…_bilinmiyor_…`. Varsayılan kayıt modu **dosya adı etiketine göre kanal seçimidir** (kanal
ayrımı kapalıyken):

- `gelen` → sol kanal (0) **müşteri**, sağ kanal (1) çağrı merkezi.
- `giden` → sağ kanal (1) **müşteri**, sol kanal (0) çağrı merkezi.
- `bilinmiyor` veya yön etiketi olmayan dosyalar atlanır.

Böylece bir telefon numarasındaki `gelen` ve `giden` dosyalarının tamamı **aynı müşteri**
konuşmacısına (farklı fiziksel kanallardan) toplanır; varsayılan olarak yalnız müşteri enroll
edilir. Çağrı merkezi tarafı (cc), yalnızca `enrollment.gsm_extract_roles` içine `cc` eklenirse
enroll edilir (`gsm_extract_roles` varsayılanı `["customer"]`).

**Kayıt** (`entries_from_gsm_directory`, varsayılan mod): her etiketli stereo dosya için müşteri
kanalı `{telefon}_customer`, çağrı merkezi kanalı `{telefon}_cc` girişine eklenir
(`channel_index` dosyaya göre 0 veya 1). `recording_id` olarak `{telefon}/{dosya}` yazılır.
Etiketsiz/mono/okunamaz dosyalar `SKIPPED_UNKNOWN` / `MONO_SKIP` / `ERROR` olarak atlanır.

İsteğe bağlı **kanal ayrımı modu** (`enrollment.gsm_use_channel_sides: true`): bu eski davranıştır.
Sol/sağ kanallar klasör genelinde çoğunluk oylamasıyla ayrılır; geçerli kayıtlar
`{telefon}_left_{rol}` ve `{telefon}_right_{rol}` konuşmacılarına toplanır. `|korelasyon| >=`
`gsm_max_correlation` kayıtlar `CROSSTALK`, iki veya daha az kanallı dosyalar `MONO`,
okunamayanlar `ERROR` sayılır.

CSV raporu sütunları: `phone_number,file,direction,left_energy,right_energy,left_speech_seconds,
right_speech_seconds,correlation,status,vote,left_role,right_role,note` (`direction`: gelen/giden).

CLI (varsayılan mod):

```bash
speaker-recognition --config config/application-gui.yaml analyze-gsm --directory data/gsm \
    --output reports/gsm-analysis.csv
speaker-recognition --config config/application-gui.yaml enroll-gsm --directory data/gsm \
    --output reports/gsm-enrollment.json
# çağrı merkezi tarafını da enroll et:
speaker-recognition enroll-gsm --directory data/gsm --extract-roles customer,cc
# eski kanal ayrımı modu:
speaker-recognition enroll-gsm --directory data/gsm --use-channel-sides
```

API: `POST /v1/enrollment/gsm-analyze` (`directory`, isteğe bağlı `csvOutput`) ve
`POST /v1/enrollment/gsm-enroll` (`directory`, isteğe bağlı `phoneNumbers` seçimi). Her iki uç da
`api.allowed_data_roots` kısıtına tabidir.

### Veri kaynakları entegrasyonu (folderLayout)

GSM klasörleri Veri Kaynakları ekranından da doğrudan yönetilebilir. Klasör kaynağı kaydında
`folderLayout` alanı yapuyı belirler:

- `flat`: mevcut davranış; her alt klasör tek konuşmacı.
- `gsm`: alt klasörler telefon numarası; her kayıt dosya adındaki gelen/giden etiketiyle
  müşteri/çağrı merkezi kanalını seçer (varsayılan mod). `gsm_use_channel_sides: true` ise
  stereo sol/sağ kanallar ayrı konuşmacı sayılır.
- `auto` ("Otomatik algıla"): önizleme sırasında ilk alt klasörlerin ses başlıkları ile kısa
  bir kanal-korelasyon örneği incelenir; bunun yanı sıra dosya adlarında `gelen`/`giden`/
  `bilinmiyor` etiketi aranır. İncelenebilir alt klasörlerin %80'i farklı konuşmacılı stereo
  **veya** isim etiketli ise `gsm`, aksi halde `flat` önerilir. Seçilen somut değer kayda yazılır.

Kayıt istatistiklerinde GSM kaynakları için `phoneCount` raporlanır ve `speakerCount` telefon sayısına eşit verilir (varsayılan yalnız müşteri çıkarılır; `gsm_extract_roles` ikisini de
içeriyorsa tahmini iki katına çıkar). Kesin geçerli/atlanan sayıları Önizle veya envanter ucunda
çalışan GSM analiziyle üretilir. Tek kaynakta yalnızca seçilen yerleşim işlenir: etiketsiz/mono
alt klasörler enrollment dışı bırakılıp uyarı listesinde gösterilir.

İlgili uçlar: `GET /v1/data-sources/preview-speakers?layout=auto|flat|gsm`,
`GET /v1/data-sources/{id}/inventory` (GSM'de `phones` + `warnings` döner),
`POST /v1/data-sources/{id}/enroll` (seçim telefona göredir) ve
`POST /v1/data-sources` / `PATCH /v1/data-sources/{id}` gövdesindeki `folderLayout` alanı.

Uzun çağrı kayıtları için `audio.over_duration_policy: truncate` önerilir; aksi halde sınırı aşan
dosyalar `ERROR` sayılır. Bir GSM numarasının tek bir kanalı çok sayıda uzun çağrı
içerdiğinde `enrollment.max_total_speech_seconds` (varsayılan 180 sn) üst sınıra ulaşılır.

Çok dosyalı bir konuşmacıda (örn. bir GSM kanalı) `enrollment.spread_sampling` açıksa ses
yayılmalı olarak toplanır: her dosyanın ilk `enrollment.spread_window_seconds` (varsayılan 30 sn)
bölümünden en fazla `enrollment.spread_per_file_seconds` (varsayılan 12 sn) gerçek konuşma
alınır ve bu örnekler dosyalar arasında sırayla (round-robin) döndürülür. Böylece 180 sn'lik
bütçe, mümkün olduğunca çok dosyadan azar azar örnekleyerek dolar; bütçe ilk turda dolmazsa
sıradaki pencerelerden (örn. her dosyanın 30–60. saniyeleri) devam edilir. Tek dosyalı
kayıtlarda ise tüm dosya kullanılır ve yalnızca son dosya 180 sn'e sığdırılacak şekilde
kısaltılır.

## İki seviyeli centroid

Bir referans dosyasındaki segment embeddingleri konuşma süresiyle ağırlıklı ortalanır:

```text
reference_centroid = normalize(sum(duration_i × embedding_i) / sum(duration_i))
```

Farklı referans centroidleri konuşma süreleriyle ağırlıklı ortalanıp tekrar normalize edilir:

```text
speaker_profile = normalize(sum(reference_duration_i × reference_centroid_i) / total_duration)
```

Bu tasarım, aynı kaydı çok sayıda kısa dosyaya bölmenin profil ağırlığını yapay biçimde artırmasını
önler. Alternatif olarak kalite skoru, SNR veya model uncertainty ile ağırlıklandırma yapılabilir;
bunun için güvenilir bir kalite ölçüsü ve kalibrasyon gerekir.

`enrollment.aggregation=multi_reference` reference embeddinglerini saklar, kalite/çeşitlilik
seçimiyle aktif alt kümeyi belirler ve aramada reference + centroid kanıtını birleştirir.
`aggregation=centroid` ise yalnız konuşma süresi ağırlıklı kişi centroidini saklar; eski
reference-level kanıtları siler ve indeks centroid kanıtıyla çalışır.

## SQLite şeması

| Tablo | Amaç |
|---|---|
| `speakers` | Stabil internal ID, external ID, görünen ad ve active durumu |
| `speaker_profiles` | Model anahtarı, boyut, normalized float32 embedding BLOB, checksum ve referans sayısı |
| `enrollment_samples` | Kaynak adı, ses SHA-256 ve konuşma süresi; varsayılan olarak ham ses değil |
| `speaker_references` | Çoklu referans embeddingi, kalite/aktivite/clipping ölçüleri ve aktif seçim |
| `metadata` | `schema_version` ve `catalog_revision` |

Embedding little-endian `float32` BLOB olarak saklanır ve BLOB SHA-256 ile korunur. Şema sürümü
`3`dür. SQLite dosyası
Git'e eklenmez; biyometrik profil içerir.

## Embedding provenance (çıkarım yapılandırması)

Enrollment sırasında embeddingi doğrudan etkileyen kritik parametreler (pencereleme
`window_seconds`/`window_hop_seconds`/`max_query_windows`/`min_segment_seconds`, ön işleme
`target_sample_rate`/`channel_mode`, VAD `threshold`/`min_speech_duration_ms`/
`min_silence_duration_ms`) JSON olarak `extraction_config` kolonuna yazılır; kısa bir parmak izi de
`config_fingerprint` kolonuna saklanır. Konuşmacı kataloğu bu parmak izini güncel yapılandırmayla
karşılaştırır ve uyuşmazlıkta `/ui/speakers` sayfasında satır bazında ⚠ rozeti ve sayfa üstünde
uyarı bandı gösterir. Eski kayıtlarda kolonlar boştur ve uyumlu sayılır; uyarıyı temizlemek için
kişiyi güncel ayarlarla yeniden kaydetmek gerekir.

## Yeniden enrollment ve model güvenliği

Aynı external ID ve aynı `model_key` ile enrollment atomik olarak profili ve sample metadata'yı
değiştirir. Farklı model ayrı profil satırıdır. Bir modelin embeddingi başka model uzayına
dönüştürülmez; model değişikliğinde yeniden enrollment gerekir.

Silme soft-delete ile `speakers.active=0` yapar, sonra arama indeksi aktif profillerden yeniden
kurulur. Verinin fiziksel olarak yok edilmesi gereken üretim senaryosu için ayrı hard-delete ve
retention politikası gerekir.

## Arama tutarlılığı

Her profil değişiminde `catalog_revision` artar. FAISS sidecar bu revision'ı taşır. Başlangıçta
model, boyut, metric, normalizasyon, vektör sayısı ve revision birlikte kontrol edilir. Yalnız
FAISS dosyasını rebuild etmek eksik model profilini oluşturmaz.

## Ham ses saklama

`store_reference_audio=false` varsayılandır. Açılırsa speaker ID doğrudan klasör adı yapılmaz;
SHA-256'dan türetilmiş klasöre model bazında kopyalanır. Bu özellik açık olsa bile erişim kontrolü,
şifreleme ve silme süresi PoC tarafından sağlanmaz.

## Alternatif persistence tasarımları

- PostgreSQL + `pgvector`: çok süreçli servis ve merkezi transaction ihtiyacı.
- Obje depolama + metadata DB: ham referansların ayrı lifecycle ile tutulması.
- Şifreli BLOB / OS key store: cihaz kaybı riskine karşı.
- HSM/TEE tabanlı matching: yüksek güvenlikli biyometri senaryoları.
- Event log + yeniden indeksleme: audit ve çok servisli mimari; PoC için gereksiz karmaşık.
