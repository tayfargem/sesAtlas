# Enrollment ve kalıcılık

## Enrollment doğrulaması

## Paket sınırı ve `SpeakerEngine`

Bu dokümandaki tüm parçalar `sa_speaker` paketindedir ve yalnızca `sa_core` üzerine
kurulur; başka bir motoru veya host katmanını içe aktarmazlar. Motorun başsız (headless)
giriş noktası `SpeakerEngine` cephe sınıfıdır:

```python
from sa_speaker import create_speaker_engine

engine = create_speaker_engine(config)  # config: SpeakerSettings
result = engine.process("call.wav")  # ProcessingResult
engine.verify("call.wav", "SPK_001")  # VerificationResult
engine.diarize("call.wav")  # list[DiarizedSegment]
engine.enroll("SPK_002", ["a.wav", "b.wav"])  # EnrollmentResult
engine.rebuild_index()  # katalog değişiminden sonra
engine.close()
```

`create_speaker_engine` motorun kendi bileşim köküdür (depo, embedder, arama backend'i,
enrollment servisi). Host katmanı (`sa_app`) aynı motorun üstüne emotion, konuşmadan metne ve
API'yi ekler; hiçbirini yeniden uygulamaz. `SpeakerPipeline` adı `SpeakerEngine` için takma
ad olarak korunur, böylece ayrıştırma öncesi içe aktarma yolları çözülmeye devam eder.

Yapılandırma yüzeyi yapısal bir protokoldur (`sa_speaker.config.SpeakerSettings`): motor,
bölümleri birleştiren `ApplicationConfig`'i içe aktarmak zorunda değildir.
`tests/unit/test_architecture_boundaries.py` ve `tests/unit/test_engine_import_isolation.py`
sınırı ve ağır backend'ler olmadan içe aktarılabilirliği doğrular.


`EnrollmentService` her istek için:

1. En az bir ses dosyası bulunduğunu doğrular; sabit bir dosya sayısı şartı uygulamaz.
2. Her dosyayı audio preprocessor'dan `enrollment` kapsamıyla geçirir (ön eleme, süre
   politikası ve analiz penceresi yalnız bu adımda uygulanır).
3. Tek stream şartını kontrol eder.
4. VAD ile her dosyadaki gerçek konuşma süresini hesaplar.
5. Koşulu sağlamayan bir dosyayı uyarı olarak ekler, loglar ve atlar; diğer dosyalarla devam
   eder (kayıt hatalı tek dosya yüzünden durmaz).
6. Toplam konuşmanın alt sınırı (`min_total_speech_seconds`) karşılanmalı; üst sınır
   (`max_total_speech_seconds`) aşılırsa yalnızca ilk `max_total_speech_seconds` kadar konuşma
   kullanılır (kayıt hatası yerine kısıtlama).
7. Konuşma segmentlerini ayrı embed eder.
8. Dosya adı, SHA-256 ve konuşma süresini metadata olarak kaydeder.

Varsayılan toplam konuşma aralığı 20–180 saniyedir. Tek bir dosya yeterli olabilir; birden fazla
dosya yüklenirse süreler toplanır. Sessizlik süre koşuluna dahil edilmez. Kayıt sırasında
atlanan dosyalar (kısa/küçük dosya, süre sınırı, clipping, konuşma içermeyen embed) `EnrollmentResult.warnings`
listesinde `{dosya_adı}: {neden}` biçiminde döner; tüm dosyalar atlanırsa kayıt "kullanılabilir
ses yok" hatasıyla reddedilir.

## Sert kayıt filtreleme (hard filtering)

`enrollment.hard_filtering` (varsayılan `false`) tek bir anahtarla kayıt öncesi filtrelemeyi
sertleştirir ve telefon çağrı arşivlerindeki **telesekreter/robot anonslarını** elemek için
tasarlanmıştır:

- `enrollment.hard_filter_min_seconds` (varsayılan `120`) altında süren kayıtlar atlanır
  (`TOO_SHORT` uyarısıyla `EnrollmentResult.warnings` içinde raporlanır); kısa anons veya boş
  kayıtlar profil alımını boşa harcamaz.
- Kalan her kaydın yalnız son `enrollment.hard_filter_tail_seconds` (varsayılan `60`) bölümü
  analiz edilir; çağrının başındaki robot konuşması yerine gerçek insan sesi hedeflenir.

Anahtar açıkken kayıt hattı ses işleme ayarlarından bağımsız bir etkin pencere kullanır:
`min_file_duration_seconds = max(audio.min_file_duration_seconds, hard_filter_min_seconds)`,
`analysis_window_origin = tail`, `analysis_window_seconds = hard_filter_tail_seconds`.
Bu etkin pencere `enrollment.preprocessor` üzerinden, ses işleme ayarlarının kendileri
değiştirilmeden uygulanır; ana analiz hattı (identify/verify/process) hiç etkilenmez — filtre
yalnız **konuşmacı kaydında** çalışır. GSM klasörleri, veri kaynakları, toplu enrollment ve
tekil yükleme dahil tüm kayıt yolları aynı enrollment preprocessor'ını kullandığı için kuralı
birlikte devralır. Kapalıyken ses işleme ayarları aynen kullanılır (davranış değişmez).

Kütüphane › Kayıt sekmesi bu kuralı **Hızlı ayarlar** paneliyle sunar: Konuşmacı Kaydet,
Toplu Kayıt ve Çok Konuşmacılı Kayıt modlarında tek "Sert kayıt filtreleme" anahtarı ile
düzenlenebilir
`hard_filter_min_seconds` (varsayılan 120) ve `hard_filter_tail_seconds` (varsayılan 60) alanları
görünür. Bu ayar kayıt türüne özel değildir; tüm kayıt yolları için geçerli bir uygulama
ayarıdır ve `POST /v1/config/save` ile yapılandırmaya kaydedilerek çalışan uygulamaya hemen
uygulanır. Sistemde bir kayıt veya benchmark işi sürerken panel kilitlenir (ayar değişikliği
işin bitmesini bekler), kayıt başarısız olursa alanlar kayıtlı değerlere geri döner ve durum
satırında hata nedeni gösterilir.

Geçerli bir kombinasyon için `hard_filter_min_seconds >= hard_filter_tail_seconds` olmalıdır;
aksi halde yapılandırma reddedilir. Sert filtre etkinken embedding provenance parmak izi etkin
kuyruk penceresini yansıtır; bu ayarın değiştirilmesi mevcut kayıtlarda uyumsuzluk rozeti
gösterir (yeniden enrollment gerekir).

## Robot/IVR rezerve profili

Telefon robotu veya IVR için `speaker_id=ROBOT` kullanılarak profil kaydedilebilir.
Bu rezerve kimlik katalogda otomatik olarak `ROBOT` etiketiyle saklanır ve normal insan
profili etiketinden ayrılır. `POST /v1/speakers/ROBOT/tag` isteğiyle etiket doğrulanabilir;
rezerve profil `HUMAN` etiketine geri çevrilemez. Etiket, insan konuşmacı adaylarını ve robot
tespitini ayırmak için kullanılacak temel metadata'dır; eşik/algoritma davranışı bu etiket
olmadan da mevcut eşleşme kurallarını kullanır.


`enrollment.register_recordings_split` (varsayılan `false`) açıkken tek bir ses kaydı
`EnrollmentService.enroll_recording` ile önce VAD·diyarizasyon kesişiminden geçirilir ve her
tespit edilen konuşmacı ayrı bir "persona" olarak kaydedilir:

- Persona kimlikleri kayıttan deterministik olarak türetilir: `544111_s1`, `544111_s2`, …
  (`registration_id_suffix`, varsayılan `_s`). Yalnız **tek** konuşmacı çıkarsa `split_applied`
  `false` olur ve düz kayıt kimliği (`544111`) kullanılır.
- Personalar toplam konuşma süresine göre sıralanır; en fazla `registration_max_personas`
  (varsayılan 4) kişi kaydedilir, fazlası atlanır ve sonuçta bir uyarı döner.
- Toplam konuşması `registration_min_persona_speech_seconds` (varsayılan 2 sn) veya
  `min_reference_speech_seconds` değerinin altında kalan persona `SKIPPED` olarak raporlanır
  (yüksek belirsizlikli çok kısa anlardan profil kirletilmez).
- Yeniden kayıt (`rerun`) aynı kayıt kimliği için mevcut persona kimliklerini **ekler**
  (reference'lar aynı persona'ya append edilir). Kimlik başka bir kayda aitse benzersiz
  `-xxxx` ekine düşer. Centroid birleştirmesi reference satırı saklamadığından, orada
  deterministik kimlik kalıbının kendisi sahipliği belgeler.
- `registration_split_analysis` (varsayılan `tail`) bölme analizinin penceresini seçer: `tail`
  sert filtre penceresini yeniden kullanır (kısa kayıtları atlar, yalnız son bölümü okur);
  `full` tüm kaydı analiz eder. Bu anahtar `hard_filtering`'den bağımsızdır.

Registration her yerde aynı çekirdek hattı kullanır:

- API: `POST /v1/enrollment/recording` (multipart: `audio_file`, isteğe bağlı
  `recording_id` ve `display_name`).
- CLI: `register-recording <dosya…>` (tek dosyada `--recording-id` ile kimlik verilebilir;
  klasör verilirse içindeki tüm sesler teker teker kayıt kimliği olarak dosya adı köküyle
  kaydedilir, indeks en sonda bir kez kurulur).
- GSM: `enroll-gsm --split` komutu ve `POST /v1/enrollment/gsm-enroll` gövdesindeki
  `split: true`; telefon bazlı seçim korunur ve her kayıt `{telefon}_{dosya_adı}` kimliğiyle
  kendi konuşmacılarına ayrılır. Veri Kaynakları ekranındaki GSM envanteri aynı "kayıt
  biçimi" seçimini sunar (`gsmMode: "split"`).
  Süre/boyut ön elemesine takılan ya da konuşma içermeyen tek bir kayıt toplu kaydı
  durdurmaz: gerekçesi `warnings` içine yazılır, boş persona listeli bir rapor döner ve
  sıradaki dosyaya geçilir.
- Kullanıcı arayüzü: "Çok Konuşmacılı Kayıt" modu aynı uca FormData ile gider.

Diyarizasyon devre dışıysa veya `diarization.max_stream_seconds` aşılıyorsa bölme yapılmaz;
kayıt tek konuşmacı olarak düz kimlikle kaydedilir (`split_applied` `false`).

## Toplu enrollment

Toplu enrollment üç giriş biçimini destekler:

- Dizin: kökün hemen altındaki klasör adı `speaker_id`, klasör içindeki desteklenen sesler o
  konuşmacının referanslarıdır. Alt klasörler de taranır.
- CSV: zorunlu `speaker_id,path`, isteğe bağlı `display_name` sütunlarını kullanır. Göreli ses
  yolları CSV'nin bulunduğu dizine göre çözülür.
- Kayıtlı veri kaynağı: klasör veya uyumlu SQLite kaynağından tüm, ilk N ya da kullanıcı
  tarafından seçilen konuşmacıları sunucu tarafında işler; tarayıcıya yeniden yükleme gerekmez.
  Envanter taranırken liste "taranıyor" durumunda ve gönderim düğmesi kilitlidir; hata
  durumunda liste üzerinden yeniden denenir.

Aynı ses yolu iki farklı konuşmacıya atanamaz ve aynı konuşmacı için çelişkili `display_name`
değerleri manifest doğrulamasında reddedilir. Enrollment hataları kullanıcı bazında raporlanır;
bir kullanıcının hatası kalan kullanıcıların işlenmesini durdurmaz. JSON raporu toplam, başarılı
ve başarısız kullanıcı sayılarını ve her kullanıcıya ait sonucu içerir.

Kayıt başlatılmadan önce arayüz bir **ön kontrol özeti** gösterir: kaç konuşmacı ve kaç dosya
kaydedileceği, kapsam (yüklenen klasörler / tüm kişiler / alfabetik ilk N / seçili kişiler /
GSM telefonları) ve ilk sekiz kimlik. Toplu kayıt bu özetle birlikte onay ister; "Listeden seç"
kipinde seçim boşken ya da envanter taranırken gönderim engellenir. Konuşmacı listesi binlerce
kişiyi barındırabildiği için arama kutusu, "Tümünü seç" / "Seçimi kaldır" ve canlı seçim
sayacı sunar; GSM telefon listesi aynı denetimleri kullanır. Seçilen dosyalar listesi toplam
boyutu, konuşmacı klasörü sayısını, klasör yolunu, dosya başına çıkarma düğmesini ve
desteklenmeyen dosyaların atlandığını gösterir.

Büyük toplu kayıtlar durdurulabilir ve duraklatılabilir: kayıt hattı her konuşmacı arasında
`JobHandle.checkpoint()` alır. Tüm sayfalarda sabit başlıktaki **iş şeridi** aşama etiketi,
ilerleme ve Duraklat/Devam/Durdur denetimlerini gösterir; denetimler
`/v1/jobs/pause|resume|stop` üzerinden iş kaydına uygulanır ve sayfa/sekme değiştirmek
onları gizlemez. Yükleme aşamasında bu denetimler devre dışıdır; ilk checkpoint'te
etkinleşir. `controllable=false` olan bir iş için bu denetimler `409` döndürür. Duraklatılan
iş sonraki checkpoint'te bekler (yeni ağır iş başlatılamaz), durdurulan iş sonraki
checkpoint'te `409 JOB_CANCELLED` ile kapanır; o ana kadar tamamlanan
konuşmacılar katalogda kayıtlıdır, geri kalanlar işlenmez. `/v1/enrollment/batch` dosya
yükleme ve konuşmacı kaydı aşamalarını ayrı `phase` değerleriyle (`upload`, `enroll`)
bildirdiğinden yüzde çubuğu iki aşama arasında geri sıçramaz.

## GSM stereo klasör enrollment

GSM çağrı arşivleri telefon numarası adlı alt klasörler (örn. `05559112233`) ve bunların içindeki
stereo kayıtlardan oluşur. Kayıt dosyalarının adı yön etiketi taşır: `…_gelen_…`, `…_giden_…`
veya `…_bilinmiyor_…`.

Telefon klasörü **özyinelemeli** taranır, çünkü bir çağrı kaydı dışa aktarımı dosyalarını çoğu
zaman bir alt dizinde tutar (`05559112233/raw_wav_files/…`). Kapsayıcı dizin şeffaftır: kayıt
yine telefon numarasına yazılır, kapsayıcının adıyla bir konuşmacı üretilmez. Her telefon
klasörü kendi alt ağacında arandığı için bir kayıt komşu numaraya atanamaz. Yalnızca ilk düzey
telefon klasörleri önemlidir.

Varsayılan kayıt modu **dosya adı etiketine göre kanal seçimidir** (kanal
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
okunamayanlar `ERROR` sayılır. `audio.min_file_duration_seconds` / `audio.min_file_size_bytes`
ön eleme kuralları geçerliyse, atlanan kayıtlar `TOO_SHORT` / `SMALL_FILE` durumuyla rapora
işlenir (hata değil, atlama).

`CROSSTALK` kayıtlar atılmaz: iki kanal da aynı konuşmayı taşıdığı için ayrılacak bir taraf
yoktur, bu yüzden kanal indeksi `None` ile `{telefon}_mono` konuşmacısına eklenir ve
`AudioPreprocessor.streams` bu ilişkili kanalları mono'ya indirger (bkz. `audio-and-vad.md`).
`MONO` ve `ERROR` kayıtlar enroll edilmez.

CSV raporu sütunları: `phone_number,file,direction,left_energy,right_energy,left_speech_seconds,
right_speech_seconds,correlation,status,vote,left_role,right_role,note` (`direction`: gelen/giden).

CLI (varsayılan mod):

```bash
speaker-recognition --config config/base.yaml analyze-gsm --directory data/gsm \
    --output reports/gsm-analysis.csv
speaker-recognition --config config/base.yaml enroll-gsm --directory data/gsm \
    --output reports/gsm-enrollment.json
# çağrı merkezi tarafını da enroll et:
speaker-recognition enroll-gsm --directory data/gsm --extract-roles customer,cc
# eski kanal ayrımı modu:
speaker-recognition enroll-gsm --directory data/gsm --use-channel-sides
```

API: `POST /v1/enrollment/gsm-analyze` (`directory`, isteğe bağlı `csvOutput`) ve
`POST /v1/enrollment/gsm-enroll` (`directory`, isteğe bağlı `phoneNumbers` seçimi). Her iki uç da
`api.allowed_data_roots` kısıtına tabidir. `split: true` ile aynı uç kanal yerine diyarlaşarak
kaydeder (bkz. "Kayıt bazlı registration"); CLI karşılığı `enroll-gsm --split`'dir.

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

Her klasör kaynağı ayrıca bir **kayıt filtresi hızlı takımı** taşıyabilir
(`recordFilters` kayıt alanı: `minDurationSeconds`, `minSizeBytes`,
`maxDurationSeconds`, `overDurationPolicy`, `cropOrigin`, `cropSeconds`). Boş
alanlar genel `audio` yapılandırmasını izler; kaydedilen değerler kaynak kaydında
saklanır ve o kaynaktan başlatılan her `enroll` koşusuna uygulanır. Takım, taban
`audio` değerlerinin yerine geçer; standart enrollment kıvrımları
(`effective_audio_config`'in katı filtre tabanı ve zorunlu kuyruk penceresi)
yine üstte önceliğini korur. `/ui/enroll` ekranı bu takımı düzenler (`POST
/ui/enroll/filters`) ve form değerlerinin net etkisini canlı önizler.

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

## Sub-center profilleme

`enrollment.aggregation=sub_center` multi_reference gibi tüm reference embeddinglerini saklar ve
arama sırasında bunların üzerine **alt merkezler** kurar. Aktif referanslar deterministik olarak
en uzak-çift (farthest-pair) yöntemiyle bölümlenir; her bölüm için konuşma süresi ağırlıklı,
L2-normalize bir alt merkez centroidi hesaplanır:

```text
sub_center_i = normalize(sum(duration_j × embedding_j) / sum(duration_j))   (j ∈ bölüm i)
```

Bölme, konuşmacı başına en fazla `enrollment.max_sub_centers` (varsayılan 3, sınır 1–8) alt merkez
üretir. Bir bölümün çapı (1 − en yakın çift benzerliği) `enrollment.sub_center_split_threshold`
(varsayılan 0.15) değerinin altına düştüğünde veya bölümde tek embedding kaldığında bölme durur.
Referanslar yeterince ayrışmıyorsa tek merkeze dönülür; bu durum güvenli fallbacktir ve aramayı
deterministik tutar. Aynı girdi her zaman aynı alt merkezleri üretir.

Alt merkezler `speaker_sub_centers` tablosunda `sub_index` sırasıyla saklanır, yazımda L2
normalleştirilir ve `upsert_sub_centers` yalnız gerçek değişimde `catalog_revision` arttırır
(aynı alt merkezler yeniden yazılırsa no-op). `select_active_references`, `upsert_profile`,
birleştirme ve referans silme aktif referans kümesini değiştirdiğinde alakasız alt merkezleri
atomik olarak temizler; indeks yeniden kurulurken `ensure_profile_sub_centers` bunları güncel aktif
referanslardan yeniden üretir. Salt okunur `get_profile`/`list_profiles` revision'ı değiştirmez.

Arama sırasında alt merkezler centroid indeksine aday vektör olarak eklenir, konuşmacıya birleştirilir
ve centroid kanıtı konuşmacının en iyi alt merkez skoru olarak hesaplanır (bkz.
`similarity-and-search.md`). FAISS `scoring_version=3` ve `profile_mode` metadata'sı taşır; diskteki
indeksin profilleme modu yapılandırmayla uyuşmazsa indeks otomatik yeniden kurulur.
`aggregation=sub_center` dışındaki modlara dönüldüğünde saklanan alt merkezler `clear_sub_centers`
ile temizlenir ve indeks yeniden kurulur.

## SQLite şeması

| Tablo | Amaç |
|---|---|
| `speakers` | Stabil internal ID, external ID, görünen ad ve active durumu |
| `speaker_profiles` | Model anahtarı, boyut, normalized float32 embedding BLOB, checksum ve referans sayısı |
| `enrollment_samples` | Kaynak adı, ses SHA-256 ve konuşma süresi; varsayılan olarak ham ses değil |
| `speaker_references` | Çoklu referans embeddingi, kalite/aktivite/clipping ölçüleri, aktif seçim ve sesin geldiği kaynak (`source_relative_path`, `data_source_id`, `data_source_name`) |
| `speaker_sub_centers` | Alt merkez embeddingleri (`profile_id`, `sub_index`, BLOB SHA-256) |
| `enrollment_runs` | Bir kayıt koşusunun kimliği, kaynağı ve **çözümlenmiş** ayarları |
| `enrollment_run_speakers` | Koşu içindeki konuşmacı sonucu (`status`, `is_new`, dosya/conuşma sayısı) |
| `speaker_run_warnings` | Koşunun atladığı kayıtlar ve gerekçeleri; iş kaydı kaybolduktan sonra da kalır |
| `metadata` | `schema_version` ve `catalog_revision` |

Embedding little-endian `float32` BLOB olarak saklanır ve BLOB SHA-256 ile korunur. Şema sürümü
`5`tir; sürüm 4 veritabanlarına yalnızca ek kolonlar ve yeni tablolar eklenir (sürüm 3'te
`speaker_sub_centers` güvenle eklenir — alt merkezler ilk `sub_center` modu başlangıcında aktif
referanslardan otomatik üretilir). SQLite dosyası Git'e eklenmez; biyometrik profil içerir.

`source_relative_path` sesin kaynak köküne göre POSIX biçimindeki yoludur; kayıtlı bir kaynaktan
gelmeyen bir referansta (CLI, yükleme) üç kolon da boştur ve konuşmacı detay sayfası bunu
"kayıtlı bir kaynaktan değil" diye söyler. Yol kayıt anındaki bir anlık görüntüdür: dosya
taşınmışsa veya kaynak kaldırılmışsa sayfa bağ değil düz metin gösterir.

`enrollment_runs.settings` **çözülmüş** ayarları tutar: kaynağın kayıt filtreleri
(`run_enrollment_overrides`) katlanmış, sonra `effective_audio_config` uygulanmış hâli. Canlı
yapılandırmayı geri okumak, koşunun kullanmadığı ayarları kaydeder. Bu bir çoğaltılabilirlik
vaadi değildir: model veya bağımlılık değiştiyse aynı ayarlarla yeniden koşmak özgün vektörleri
üretmez.

## Embedding provenance (çıkarım yapılandırması)

Enrollment sırasında embeddingi doğrudan etkileyen kritik parametreler (pencereleme
`window_seconds`/`window_hop_seconds`/`max_query_windows`/`min_segment_seconds`, ön işleme
`target_sample_rate`/`channel_mode`, VAD `threshold`/`min_speech_duration_ms`/
`min_silence_duration_ms`) JSON olarak `extraction_config` kolonuna yazılır; kısa bir parmak izi de
`config_fingerprint` kolonuna saklanır. Konuşmacı kataloğu bu parmak izini güncel yapılandırmayla
karşılaştırır ve uyuşmazlıkta `/ui/catalog` sayfasında satır bazında ⚠ rozeti ve sayfa üstünde
uyarı bandı gösterir. Eski kayıtlarda kolonlar boştur ve uyumlu sayılır; uyarıyı temizlemek için
kişiyi güncel ayarlarla yeniden kaydetmek gerekir.

`extraction_config_diff` (aynı modül) saklanan ile güncel yapılandırmayı **anahtar anahtar**
karşılaştırır: `mismatched_speaker_ids` yalnızca "uyumsuz" diyor, bu farklı **parametreleri**
söyler. Artık yapılandırmada olmayan ama saklanmış bir anahtar da `current` değeri olmadan
listelenir, böylece bir ayarın kaldırılması görünür olur. `/v1/speakers/{id}` ve konuşmacı detay
sayfası bu tabloyu gösterir.

## Konuşmacı detay sayfası

`/ui/speakers/{id}` tek bir konuşmacının kayıt kökenini gösterir: kimlik, model başına profil
durumu, **kullanılan kayıtlar** (dosya adı *ve* kaynak köküne göre yolu, kanal, süre, aktivite,
kırpılma, kalite, eklenme zamanı, aktif/seçilmemiş), **kayıt ayarları** (o konuşmacının en son
referansının kendi `extraction_config` değerleri, güncel yapılandırma yanında ve farklılar
işaretli), **kayıt koşuları** ve **atlanan kayıtlar** (koşunun verdiği gerekçeyle).

Bilinen bir konuşmacı 404 döner. Pasif (soft-delete) konuşmacı bir uyarıyla render edilir:
birleştirme veya geri alma kararından önce kaydı incelemek değerlidir. Sayfa bir gezinme girdisi
değildir; katalogdan, kayıt ekranından ve biten bir işin sonucundan açılır. Katalogdaki satır içi
referans kartı hızlı görünüm olarak kalır ve detay sayfasına bağlanır.

Panel `catalog` girdisini işaretler, çünkü operatör oradan gelir.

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
