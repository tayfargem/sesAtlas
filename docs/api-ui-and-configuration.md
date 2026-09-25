# REST API, web arayüzü ve yapılandırma

## Kalıcı arka plan işleri

Ağır analiz, kayıt ve benchmark işleri `data/` içindeki `jobs.db` SQLite tablosunda
`jobId`, `requestId`, durum, ilerleme ve hata snapshot'ı olarak saklanır. Aktif iş
`GET /v1/jobs/active`, son işler `GET /v1/jobs` ve tek iş ayrıntısı
`GET /v1/jobs/{jobId}` üzerinden okunur. `X-Request-ID` isteğiyle başlatılan işlerde
job snapshot'ında aynı `requestId` korelasyon anahtarı olarak yer alır. Duraklatma,
devam ettirme ve iptal mevcut kontrollerle çalışır; iptal edilen işin kalıcı durumu
`cancelled`, başarısız işin durumu `failed` olarak raporlanır. İş bitince `completed`
durumu ve mümkünse son hata metni saklanır; ses, embedding veya kimlik bilgisi
snapshot'a yazılmaz.

`speaker_recognition.audit` logger'ı ayrıca her HTTP isteğini JSON audit kaydı olarak
yazar: `requestId`, method, path, status, duration ve mevcutsa `jobId` alanları
`X-Request-ID` ile korelasyon kurar. Kayıtlar istek/response gövdesi, ses, embedding
veya kimlik bilgisi içermez.

`api.auth_required` açıkken `/v1/*` istekleri `Authorization: Bearer ...` başlığıyla
korunur. Token `api.auth_token_env` ile belirtilen ortam değişkeninden okunur ve
YAML'da saklanmaz. `/health`, `/ready`, OpenAPI ve docs yolları public kalır.

`api.cors_origins` dolu olduğunda yalnızca listelenen origin'lere CORS yanıt
başlıkları eklenir. `api.rate_limit_requests` sıfırdan büyükse IP başına pencere
bazlı istek sınırı uygulanır; `OPTIONS` preflight istekleri sayılmaz ve limit
yanıtı `429 RATE_LIMITED` ile `Retry-After` başlığı döner. Varsayılan değerler
geliştirme/demo modunda bu kontrolleri kapalı tutar.

## Web ekranları

- `/` ve `/ui` (307 yönlendirme): tek çalışma alanı sayfasına (`/ui/workspace`) gider.
- `/ui/workspace`: **Çalışma Alanı** — tüm görevlerin tek ekranı. Beş sekme: **Kaynaklar**
  (veri kaynağı envanteri), **Kayıt** (paylaşılan kayıt bileşeni, varsayılan sekme),
  **Analiz** (kaynak-önce analiz araçları), **Katalog** (konuşmacı kataloğu) ve **Bütünlük**
  (ortak sağlık raporu). `?tab=sources|register|analysis|catalog|coherence` derin bağlantısı
  sekmeyi açar; sekme verilmezse varsayılan **Kayıt**'tır. `?tab=register&source=<id>` kayıt
  sekmesini bu veri kaynağı ön seçili açan derin bağlantıdır (Kaynaklar sekmesindeki "Kayıt"
  düğmesinden gelir). Eski sayfalar 307 ile buraya yönlenir (`/ui/tools`→`?tab=analysis`,
  `/ui/data`→`?tab=sources`, `/ui/speakers`→`?tab=catalog`, `/ui/library`→sekmeli
  eşleme `register|catalog|coherence`, `source` korunur).
  Son açılan sekme `sesatlas-last-tab` ile `localStorage`'da saklanır ve düz yeniden yüklemede
  geri gelir; ancak açık bir `?tab=` bağlantısı (yukarıdaki derin bağlantılar) hatırlanan
  değeri ezip o sekmeyi açar, `?tab=` yoksa varsayılan `register` yerine son sekme açılır.
- **Analiz** sekmesi: identify, verify, çoklu konuşmacı, duygu analizi ve transcribe modları tek
  panelde; **kaynak-önce** akışla çalışır: önce ses kaynağı seçilir (**1 · Ses kaynağı**: tek
  dosya, toplu dosya/klasör, kayıtlı veri kaynağı veya kütüphanenin saklanan referans kayıtları),
  ardından işlem seçilir (**2 · İşlem**). Tek dosya tekil sonuç üretir; diğer kaynaklar her
  dosyayı ayrı analiz eder ve sonuçları dosya başına tabloda (genişletilebilir detay + CSV dışa
  aktarma) gösterir. Sayfanın sağ üstündeki "Konuşmacı kaydet" eylemi Kayıt sekmesine doğrudan
  bağlanır. **Çoklu konuşmacı (process)** sonuçlarında her konuşmacı kartı katalog eylemleri
  sunar: **Kataloğa kaydet** (seçili konuşmacıyı yeni kişi olarak — isteğe bağlı görünen ad,
  otomatik `slug-xxxx` kimlik), **Birleştir…** (seçili konuşmacıyı kayıtlı bir kişiye
  kaydeder; en yakın aday ön seçilidir) ve **Eşleşme ara** (analiz aday listesini gösterir,
  her aday tek tıkla birleştirilebilir). Eşleşen konuşmacılar doğrudan **Referans ekle →
  kimlik** düğmesi sunar. Eylemler hem tek dosya sonucunda hem de tüm toplu kaynaklarda
  (klasör yüklemesi dahil) çalışır: klasör yüklemesi analiz sonrası sunucuda kısa ömürlü
  tutulur ve her satırın kaydı o dosya üzerinden çözülür.
- **Kayıt** sekmesi paylaşılan kayıt bileşenini (`ui/enrollment.py`) kullanır: tekli
  enrollment, "Çok Konuşmacılı Kayıt"
  (`register_recordings_split`; `544111_s1`, …), klasör/CSV ile toplu enrollment ve kayıtlı veri
  kaynağından toplu enrollment. Üç kayıt türü de aynı formda, aynı "Hızlı ayarlar" panelinde ve
  aynı gönderim akışıyla çalışır. Kayıt sekmesi tüm kayıt türlerinde geçerli bir uygulama ayarı
  olan **Hızlı ayarlar** panelini sunar: tek bir "Sert kayıt filtreleme" anahtarı ve düzenlenebilir
  preset alanları (`hard_filter_min_seconds` varsayılan 120, `hard_filter_tail_seconds` varsayılan
  60); değişiklikler `POST /v1/config/save` ile yapılandırmaya yazılır, süren bir ağır iş varken
  panel kilitlenir ve kayıt hatasında alanlar kayıtlı değerlere döner. Toplu kayıt formu
  gönderimden önce **ön kontrol özeti** üretir (konuşmacı/dosya sayısı, toplam boyut, ilk sekiz
  kimlik ve kapsam) ve bu özetle onay ister; envanter taranırken veya boş seçimde gönderim
  kilitlidir. Konuşmacı seçimi arama kutusu, "Tümünü seç"/"Seçimi kaldır" ve canlı seçim sayacıyla
  sunulur (GSM telefon listesi dahil), envanter hatasında "Yeniden dene" görünür ve seçilen dosya
  listesi toplam boyut, konuşmacı klasörü sayısı, göreli yol, dosya çıkarma ve atlanan dosya
  notu gösterir. Seçilen dosyalar yüklenmeden önce tarayıcıda ön kontrolden geçer: her dosya
  `AudioContext.decodeAudioData` ile çözülür, süresi listede gösterilir ve
  `audio.min_file_duration_seconds` altındaki dosyalar ile `audio.max_duration_seconds`
  üstündeki dosyalar (politika `truncate` değilse) gönderimden çıkarılıp sayıları görünür
  biçimde bildirilir. `truncate` politikasında uzun dosyalar "baştan kesilecek" notuyla
  yüklemeye devam eder. Süre belirteçleri canlı yapılandırmadan okunur; kod içinde sabit
  süre yoktur. Tarayıcı çözemediği biçimler sessizce atlanır (sunucu doğrulaması geçerlidir).

### Erişilebilirlik

- Tüm sekme çubukları (Çalışma Alanı, Kayıt türü, Analiz işlem türü) gerçek tab semantiği
  kullanır: `role=tablist/tab/tabpanel`, `aria-selected`, `aria-controls`/`aria-labelledby`,
  yalnız seçili sekmede `tabindex=0` olan "roving" yapı ve `←`/`→`/`Home`/`End` ile gezinme.
  Klavye ile seçimde odak seçilen sekmeye taşınır, fare tıklamasında odak yerinde kalır.
- Dosya bırakma alanları `role=button` + `tabindex=0` kazanır; `Enter`/`Space` dosya seçiciyi
  açar (klavye kullanıcıları için daha önce dosya seçmenin yolu yoktu).
- İlerleme çubuğu `aria-live="off"` ile sessizdir (her tik yeniden okunmaz); durum değişimleri
  ayrı bir `role=status` bölgesine bir kez yazılır, hata mesajları `role=alert` ile bildirilir.
- İşlem bitince odak sonuç kutusuna, hata durumunda mesaj kutusuna taşınır.
- `theme.js` içindeki paylaşılan yardımcılar: `window.sesatlasTabs` (sekme davranışı),
  `window.sesatlasDropKeys` (klavye ile dosya seçici), `window.sesatlasJobStrip` (iş şeridi).
- İç içe `role="tabpanel"` kullanılmaz: çalışma alanının beş paneli dış sekmelerin
  `tabpanel`'idir; analiz modları (`workFormPanel`) ve kayıt modları (`en-workFormPanel`) bu
  panelin içinde düz bölüm olarak kalır, ekran okuyucuya çift panel ilan edilmez.
- Yeniden adlandırma iptal edilince veya birleştirme paneli kapatılınca odak, işlemin
  başlatıldığı düğmeye geri döner (`start-rename` / `toggle-merge`); birleştirme paneli
  açıldığında odak ilk seçim alanına taşınır.

### Stil katmanları

Sayfalar artık satır içi `<style>` bloğu taşımaz; dört katman linklenir:

1. `/ui/base.css` — tüm ekranların paylaştığı yerleşim (kabuk, kart, form, dosya listesi,
   mesaj kutusu, açık tema karşılıkları). Tasarım belirteçleri (`:root`) burada **tanımlanmaz**;
   yalnızca `theme.css` içindeki belirteçleri `var(...)` ile tüketir.
2. `/ui/library.css` — kayıt bileşeni, katalog ve bütünlük kuralları; `/ui/tools.css` —
   analiz paneli ekleri (dar kabuk, `identify` iki sütun düzeni, benzerlik halkası);
   `/ui/workspace.css` — çalışma alanına özel kurallar (panel başlık boyutları, ses
   çalar stilleri, `#panel-sources` kapsamında veri kaynağı kartları).
3. `/ui/theme.css` — her sayfada yüklenen, sistem temasına duyarlı son geçersiz kılma katmanı.

Önerilen hedef sıra `theme.css` (belirteçler + üst kısım) → `base.css` (yalnız yerleşim) →
sayfa CSS'i → küçük kapsamalı geçersiz kılmalardır. Bugünkü sırayla `theme.css` en son
yüklenir ve ~40 `!important` ile kazanır; sırayı tersine çevirmek için `!important`
temizliği görsel QA ile birlikte yapılmalıdır (şimdilik ertelidir).

Kural kümesi eşitliği commit sırasında betikle doğrulandı: her sayfanın önceki satır içi
kurallarının tamamı yeni katmanlarda mevcut, kaldırılan kural yok. Katalog sekmesi katalogun yönetimini taşır: arama, durum filtresi
  (Aktif/Silinenler/Tümü), sıralanabilir kolonlar, sayfalama (200'er), CSV dışa aktarma, satır içi
  yeniden adlandırma, çoklu seçim ile toplu silme/geri açma, kişi birleştirme; kişi başına model
  rozetleri (embedding modeli, referans sayısı, boyut ipucuyla) ve referans listesi/tekil referans
  silme (aktif set + centroid otomatik yeniden hesaplanır). Kimlik benzersizdir; görünen adlar
  serbestçe tekrarlanabilir. "Yinelenenleri bul…" aracı katalogdaki birbirine çok benzeyen aktif
  kişileri tarar: otomatik birleştirme eşiğinin (varsayılan 0.95) üzerindeki çiftleri gruplar
  hâlinde tek tıkla birleştirme sunar, eşik altı çiftleri satır satır manuel birleştirme önerisi
  olarak listeler. Bütünlük sekmesi ortak `/v1/coherence` raporunu gösterir (yapılandırma
  uyumsuzlukları, yinelenen gruplar, ince kayıtlar, model kapsamı); merge eylemleri Katalog
  sekmesinin birleştirme akışına, "Yeniden kaydet" eylemleri Kayıt sekmesine bağlanır.
- `/ui/speakers`: Eski katalog adresi; `/ui/workspace?tab=catalog` öğesine yönlendirir.
- `/ui/dashboard`: Veri seti seçimi, yeni deney çalıştırma, kalıcı benchmark geçmişi ve seçili
  koşumun başarısızlık noktası özeti (katalog kapsamı, eşik-engelli sorgular, karışıklıklar).
  **Metrik, benzerlik eşiği ve Top1–Top2 farkı veri seti başına `localStorage`'da saklanır**
  (`sesatlas-benchmark-prefs`); sayfa her yeniden yüklendiğinde `applyMetricProfile()` bunları
  sıfırladığı için bu değerler profil varsayılanlarının üzerine yeniden uygulanır. Koşu
  geçmişinden iki koşum işaretlendiğinde **İki koşum karşılaştırması** paneli açılır: Top-1,
  known recall, unknown red, hata oranı, RTF, P95 gecikme, dosya/sn ve süre için önceki → sonraki
  değeri ve ▲/▼ ile yön deltası gösterilir (düşük olanın iyi olduğu metrikler ters işaretlenir).
- `/ui/benchmark-details?id=<koşu>`: Tek koşumun ayrıntılı görünümü — kişi başına isabet tablosu,
  karar gerekçe dağılımı, eksik konuşmacılar, karışıklık çiftleri, işlenemeyen dosyalar ve
  koşumlar arası top1/kapsam trend grafiği.
- **Kaynaklar** sekmesi (eski `/ui/data` adresi artık `?tab=sources`'a yönlendirir): Klasör/SQLite
  veri kaynakları ile dosya, konuşmacı, boyut ve süre istatistikleri;
  yol elle girilebilir veya masaüstü dosya yöneticisinden (sistem penceresi) seçilebilir.
  Taşınan/yeniden adlandırılan kaynakların adı, türü ve yolu düzenlenebilir. Klasör kaynakları
  için "Yerleşim" seçeneği sunar: **Düz konuşmacı klasörleri** (her alt klasör tek kişi) veya
  **GSM stereo telefon kayıtları** (numara adlı alt klasörler). Varsayılan modda her kayıt
  dosyasının adındaki `gelen`/`giden` etiketi müşteri/çağrı merkezi kanalını seçer
  (`gelen`→sol müşteri, `giden`→sağ müşteri); `gsm_use_channel_sides: true` ise stereo sol/sağ
  kanallar ayrı konuşmacı sayılır. "Otomatik algıla" önizlemede ilk alt klasörlerin ses
  başlıklarını, kanal korelasyonunu ve dosya adı etiketlerini inceleyip yerleşimi önerir; GSM
  olmayan alt klasörler uyarıyla atlanır. Kaynak kartlarındaki "Kayıt" bağlantısı derin bağlantıdır:
  `/ui/workspace?tab=register&source=<id>` kayıt sekmesini açıp bu kaynağı ön seçer; toplu enrollment
  ve GSM "Kayıt biçimi" seçimi (`gsmMode: "split"` ile `{telefon}_s1`, … diyarlama) kayıt
  sekmesinden çalıştırılır.
- `/ui/architecture`: Dinamik veri akışı, blok ayrıntıları ve opsiyonel aşama anahtarları.
  Sayfa ayrıca `GET /ready` uç noktasını 10 saniyede bir yoklayarak canlı bir durum satırı
  gösterir: ölçülen gidiş-dönüş gecikmesi (`Canlı · 42 ms`), etkin blok kapsamı
  (`8/10 blok etkin`) ve çalışan cihaz. Böylece diyagramın çizimi ile gerçekten koşan hattın
  uyuşup uyuşmadığı görülür; uç hazır değilse satır kırmızıya döner.
- `/ui/settings`: Model, VAD, diarization, arama, threshold, enrollment, benchmark, API güvenliği
  (`allow_local_file_dialog`, `allowed_data_roots`), konuşmacı yönetimi (kopya tespiti ve
  birleştirme eşikleri) ve günlükleme ayarları. **Ayarlarda ara** kutusu yazarken etiket,
  noktalı yol ve açıklama metni üzerinden filtreler; arama sırasında kategori sekmeleri
  gizlenir ve tüm bölümlerde eşleşen alanlar gösterilir (`Escape` veya **Temizle** aramayı
  sıfırlar). Her bölüm başlığında kalıcı bir çapa (`#`) bulunur: `/ui/settings#cfg-arama`
  gibi bir bağlantı hedef bölümün ait olduğu kategori sekmesini açıp o bölümü `:target` ile
  vurgular. Bölüm içindeki alanlar geniş ekranda iki sütunlu ızgarada dizilir, dar ekranda
  tek sütuna döner.
- `/docs`: FastAPI/OpenAPI teknik ekranı.

Tüm ekranlar aynı sabit ürün başlığı, ana gezinme, tema anahtarı ve yardımcı bağlantıları
içeren altlığı kullanır. Dar ekranlarda gezinme ve altlık dikey düzene geçer.
Renk, yüzey, sınır, durum ve odak değerleri `ui/theme.py` içindeki ortak semantik tasarım
token'larından gelir. Sayfaya özel stiller yerleşimi yönetir; tema rengi tanımlamaz. Böylece kart,
form, mimari düğüm, metrik ve kod yüzeyleri açık/koyu modda aynı kontrast kurallarını izler.
Altlık proje sürümünü doğrudan gösterir. “Backend sürümleri” ayrıntısı algoritma sözleşmesi
sürümleriyle çalışan embedding, arama, VAD, diarization, duygu ve STT backend kimliklerini
`GET /v1/version` üzerinden gösterir.

Tema anahtarı bir düğme durumu olarak `aria-pressed` (açık tema etkin mi) ve erişilebilir
bir `aria-label` yayımlar. Kullanıcı bir tema seçip `localStorage`'a yazdıysa bu seçim
kazanır; henüz seçim yoksa sayfa işletim sisteminin `prefers-color-scheme` tercihini izler ve
tercih çalışma sırasında değişirse temayı anında günceller.

Analyze ekranının Analiz sekmesi identify, verify, multi-speaker process, emotion ve transcribe
işlemlerini mod düğmeleriyle tek panelde sunar; enrollment akışları Kayıt
sekmesindeki paylaşılan kayıt bileşenindedir. Panel kaynak-önce çalışır: **Tek dosya** ile tekil
sonuç, **Toplu dosya/klasör**, kayıtlı **veri kaynağı** veya **Kütüphane** (kataloğun `store_reference_audio`
ile saklanan referans kayıtları) ile dosya başına tablo + CSV dışa aktarma üreten toplu analiz
yapılır; toplu sonuçlarda tek bir dosyanın hatası tüm işi durdurmaz ve `ERROR` satırı olarak
görünür. Sonuç tablosu **Sütun filtresi** kutusuyla dosya adı, özet ve hata metni üzerinden
anında daraltılır (eşleşen/toplam satır sayısı canlı gösterilir). Hatalı satırlar varsa
**Yalnız hatalıları yeniden dene** düğmesi belirir; aynı istek kurucusu üzerinden yalnız
başarısız satırların dosyaları (klasör yüklemesinde `relative_paths`, kayıtlı kaynak ve
kütüphanede `sourcePath`) yeniden gönderilir, böylece hatalı bir dosya yüzünden tüm top
işinin yeniden koşulması gerekmez. "Çok Konuşmacılı Kayıt" modu tek bir kaydı
`register_recordings_split` kuralıyla diyarlaşıp her konuşmacıyı `544111_s1`, `544111_s2`, …
kimlikleriyle kaydeder; sonuç ekranı konuşmacı başına tespit edilen süre ve kayıt durumunu
listeler. Benzerlik `92.7 puan` gibi 0–100 sunum
ölçeğinde görselleştirilse de ham `0.9266` skorunu ve bunun olasılık olmadığını gösterir.
Toplu kayıt, bilgisayardan klasör/CSV yüklemeye ek olarak kayıtlı klasör veya uyumlu SQLite
kaynağından tüm, ilk N ya da açıkça seçilen kişileri alabilir. Kayıtlı kaynak seçildiği anda
envanter kendiliğinden taranır (kullanıcının kaynak listesinde ayrıca bir işlem yapması
gerekmez): kaynak içeriği "Tüm kişiler"/"İlk N" modlarında salt okunur bir liste olarak, "Listeden
seç" modunda seçim kutularıyla gösterilir; taranan kaynak, boş liste veya hata durumları
"taranıyor / 0 kişi" gibi sessiz sıfırlar yerine açıkça yazılır.

“Kişiyi Tanı” tek ön işleme/embedding çalıştırmasıyla Hybrid, Cosine, L2 ve Hamming sonuçlarını
yan yana gösterir; UNKNOWN kararında en yakın adayın kimliği ve ham skoru da korunur. Tüm web
ekranları sistem temasını varsayılan alır; tema düğmesiyle seçilen açık/koyu tercih tarayıcıda
kalıcı tutulur.

## Temel endpointler

| Method/path | Amaç |
|---|---|
| `GET /health` | Süreç canlı mı? Modeli yüklemek zorunda değildir. |
| `GET /ready` | Seçili model, DB, VAD/diarization dosyaları kullanılabilir mi? |
| `GET /v1/version` | Uygulama, algoritma sözleşmesi ve etkin backend sürüm/envanteri; `devices` alanında bileşen bazında çözümlenmiş cihaz (cpu/cuda) bilgisi. `resources` alanı tespit edilen `cpuBudget`, `memoryBudgetMb` ve `threadBudget` değerlerini raporlar. |
| `GET /v1/speakers` | Aktif konuşmacıları listeleme; `includeInactive=true` silinmişleri de döndürür. Her satır `models` alanında kişi başına `{modelKey, dimension, profileCount, referenceCount}` dökümünü içerir. Aktif referansların embedding çıkarma yapılandırması mevcut ayarlardan sapıyorsa satır `configMismatch=true` döner. |
| `GET /v1/speakers/config-status` | Güncel kritik embedding parametrelerini (`currentConfig`), parmak izini ve aktif ayarlardan sapan konuşmacı sayısı/listesini döndürür. |
| `GET /v1/coherence` | Ortak katalog sağlık raporu — kütüphane yönetim ekranının "Bütünlük" sekmeleri ve basit sorgular aynı veriyi birlikte tüketir. `checks=config,duplicates,thinSpeakers,coverage` (virgülle ayrılmış alt küme, varsayılan tümü) ve `minActiveReferences` (varsayılan 2) kabul eder. `config` eşleşmeyen parmak izindeki konuşmacıları, `duplicates` örtüşme kümelerini/önerilerini, `thinSpeakers` minimum referans altındaki kişileri, `coverage` model başına konuşmacı sayısı ve eksik model anahtarlarını döndürür. Yassı `issues` listesi her bulgu için `{kind, severity, speakerIds, detail, action}` taşır; bilinmeyen `checks` değeri 422 döner. |
| `GET /v1/embedding-models` | Bilinen embedding modellerinin etiket/yaklaşım metadata'sı (imza çıkarım yöntemi açıklaması). |
| `PATCH /v1/speakers/{id}` | Görünen adı günceller (`displayName`); metadata değişikliğidir, indeks rebuild gerektirmez. |
| `POST /v1/speakers/{id}/restore` | Soft-delete edilmiş kişiyi geri açar ve indeksi yeniler. |
| `GET /v1/speakers/{id}/references` | Kişinin aktif modeldeki tüm referanslarını (aktif/pasif) listeler. |
| `DELETE /v1/speakers/{id}/references/{ref}` | Tekil referansı siler; aktif set ve centroid yeniden hesaplanır, indeks yenilenir. Son referans silinemez. |
| `POST /v1/enrollment` | Çoklu referansla profil oluşturma/değiştirme. `mode=newPerson` verilirse girilen ad görünen ad olur ve benzersiz kimlik (`slug-xxxx`) otomatik üretilir; varsayılan `existing` mevcut kimliğe ekler. |
| `POST /v1/enrollment/batch` | Klasör yapısı veya CSV eşlemesiyle çoklu profil oluşturma/değiştirme. |
| `POST /v1/enrollment/recording` | Tek bir kaydı diyarlaşıp her konuşmacıyı ayrı persona olarak kaydeder (multipart: `audio_file`; isteğe bağlı `recording_id`, `display_name`). `enrollment.register_recordings_split` açıkken `544111_s1`, `544111_s2`, … kimlikleri üretilir; tek konuşmacı çıkarsa düz kimlik kullanılır. Yeniden kayıt aynı kimlikleri **ekler**; başka kayda ait çakışan kimlik benzersiz `-xxxx` ekine düşer. CLI karşılığı `register-recording`. |
| `DELETE /v1/speakers/{id}` | Soft-delete ve indeks rebuild. |
| `POST /v1/speakers/bulk` | `{action: "delete"\|"restore", speakerIds: [...]}` — tek işlemde toplu soft-delete/geri açma, tek indeks rebuild; eksik kimliklerde 404. |
| `POST /v1/speakers/merge` | `{sourceId, targetId}` — kaynak kişinin tüm referanslarını hedefe taşır (birebir yinelenen ses kanıtlarını atar), hedefin etkilenen model centroid'lerini yeniden hesaplar, kaynak kimliğini katalogdan kaldırır. |
| `GET /v1/speakers/duplicates` | Katalogdaki aktif kişileri yeniden karşılaştırır (mevcut arama backend'i + `score_speaker`; her kişi `speaker_management.dedup_top_k` aday sorgular). `duplicate_score_threshold` üzerindeki çiftler bağlantılı bileşenler olarak `autoMergeCandidates` içinde, eşik ile `suggestion_score_threshold` arasındakiler `suggestions` içinde döner; `metric` (`auto` ise `search.metric`), eşikler ve `catalogSize` yanıta eklenir. `speaker_management.dedup_enabled` veya `search.enabled` kapalıysa `enabled: false`. |
| `POST /v1/speakers/duplicates/auto-merge` | Taramayı yeniden yapıp her otomatik birleştirme grubunu kanonik (en çok referanslı) kimliğe birleştirir; isteğe bağlı `{canonicalIds: [...]}` yalnızca seçili grupları işler. Referanslar taşınır (birebir yinelenen ses atılır), centroid'ler yeniden hesaplanır ve indeks bir kez yeniden kurulur; grup başına `{canonicalId, mergedIds, movedReferenceCount, droppedDuplicateCount}` döner. Grup yoksa `status: "NO_DUPLICATES"`. |
| `POST /v1/embed` | Tek ses embedding metadata'sı; ham vektör varsayılan kapalı. |
| `POST /v1/identify` | Tek speaker stream araması; `all_metrics=true` dört metriği birlikte döndürür. |
| `POST /v1/verify` | İddia edilen tek profile karşı ACCEPT/REJECT. |
| `POST /v1/diarize` | Geçici speaker zaman segmentleri. |
| `POST /v1/process` | Kanal/diarization sonrası bütün speaker sonuçları ve timing. |
| `POST /v1/process/enroll` | Çoklu konuşmacı analizinde tespit edilen tek konuşmacıyı kataloğa kaydeder (JSON: `source`, `speakerLabel`, `mode`, `displayName?`, `speakerId?`). `source` çözümlenmesi: `{token}` tekil yükleme (playback/retention belirteci), `{token, path}` klasör yükleme toplu satırı (belirteç kökü içindeki göreli yol, dışarı taşma 422), `{path}` kütüphane deposu veya kayıtlı klasör kaynağı içinde mutlak yol. Analiz belirteç üzerinden deterministik yeniden çalıştırılır; `mode=newPerson` benzersiz `slug-xxxx` kimliği üretir, `mode=existing` tespit edilen konuşmacının segmentlerini mevcut kişiye **ekler** (birleştir — hiçbir şey silinmez). Kayıt kalite kontrolleri (`enrollment.min_total_speech_seconds` aralığı) geçerli, kayıt seviyesi sert filtre/pencere kuralları uygulanmaz (girdi onaylı konuşma dilimleridir). Bilinmeyen `speakerLabel` → 422, süresi dolmuş belirteç → 410, tanınmayan yol → 422. |
| `POST /v1/emotion` | Kanal/diarization başına akustik duygu zaman çizelgesi ve özet skorlar. |
| `POST /v1/transcribe` | Seçili yerel STT modeliyle Türkçe transkript ve kalıcı koşu artefaktları. |
| `POST /v1/analysis/batch` | Çok dosyalı toplu analiz — tek işlem, tüm kaynak türleri. **Multipart** gövde (folder yükleme) `operation`, `relative_paths` + `audio_files`; opsiyonel `speaker_id`, `metric`, `all_metrics` alır. **JSON** gövde (`Content-Type: application/json`) kayıtlı kaynakları çözer: `{"operation", "paths", "source": {"type": "data-source", "id"} veya {"type": "library"}, "speakerId", "metric", "allMetrics"}`. Aynı beş işlemi (`identify \| verify \| process \| emotion \| transcribe`) destekler; sonuçlar dosya başına `COMPLETED`/`ERROR` satırları olarak `{total, completed, failed, results}` içinde döner ve `phase=upload → analyze` ilerlemesiyle tek ağır iş slotunu kullanır. Her satır işlenen dosyanın kök içinden yolunu `sourcePath` alanında taşır (görünen `file` alanı tekil dosya adıdır). Multipart `process` çalışmasında yanıt, tespit edilen konuşmacı kayıtları için sunucuda kısa ömürlü tutulan yükleme ağacı belirteci `retentionToken` ekler; `POST /v1/process/enroll` bu belirteç + `sourcePath` ile kaynak satırdan çözer. |
| `WS /v1/stream` | 8 kHz PCM16LE stereo telefon akışını kanal başına konuşmacı olarak işler. |
| `WS /v1/stream?emotion=true` | Mevcut akışa 10/5 saniyelik periyodik duygu olaylarını opt-in ekler. |
| `GET /v1/benchmarks` | Son benchmark koşularını dashboard için listeler. |

Benchmark koşumu, kaynaktan toplu kayıt ve `/v1/enrollment/batch` yüklemesi senkrondur;
yürütme sırasında istemci `GET /v1/jobs/active` uçunu yoklayarak yüzde çubuğu, işlenen
dosya/kişi sayısı, geçen süre ve son ilerleme yaşı bilgisini alabilir. Aynı anda tek ağır
iş çalışır; meşgulken başlatılan istek `409 JOB_BUSY` döner. Arayüzler bu yoklamayı
otomatik yapar ve 4 saniyeden uzun süre ilerlemeyen işleri "son ilerleme X sn önce"
notuyla işaretler.

Toplu kayıt işleri (`/v1/enrollment/batch`, `/v1/data-sources/{id}/enroll`,
`/v1/enrollment/gsm-enroll`) her öğe arasında kontrol noktası (checkpoint) alır:
`POST /v1/jobs/pause` ile duraklatılan bir iş sonraki öğede bekler, `resume` ile devam
eder ve `stop` ile sonraki öğede `409 JOB_CANCELLED` ile kapanır; o ana kadar tamamlanan
öğeler katalogda kayıtlıdır, kalanlar işlenmez. `/v1/enrollment/batch` iki aşamalı
ilerler: önce `phase=upload` ile dosyalar yüklenir, ardından `phase=enroll` ile
konuşmacılar kaydedilir; toplu analiz işleri (`/v1/analysis/batch` multipart veya JSON,
`/v1/data-sources/{id}/process-batch`, `/v1/library/process` — son ikisi
`/v1/analysis/batch` ile aynı doğrulama/çözümleme yardımcılarını kullanan ince takma
adlardır) de checkpoint alır, yükleme yapan `/v1/analysis/batch` `phase=upload → analyze` aşamalarından geçer ve
dosya başına başarısızlıklar tüm işi durdurmaz (per-dosya `ERROR` satırı).
Yükleme aşamasında duraklatma/durdurma denetimleri devre dışıdır
(denetimler ilk checkpoint'te etkinleşir). Duraklatma sırasında iş kaydı meşgul kalır;
yeni ağır işler `409 JOB_BUSY` döner. Anlık görüntüdeki `state` alanı
`running|paused|cancelled`, `controllable` alanı ise checkpoint alan işlerde `true` olur.

Tüm sayfalarda sabit başlık içinde bir **iş şeridi** bulunur: `GET /v1/jobs/active`
yoklanır, aşama etiketi (Dosyalar yükleniyor / Konuşmacı kaydediliyor / Sesler
analiz ediliyor), yüzde,
geçen süre, geçerli dosya ve — yalnızca `controllable` işlerde — Duraklat/Devam/Durdur
denetimleri gösterilir. Böylece sekme veya sayfa değiştirmek çalışan bir kaydın
denetimlerini gizlemez; şerit her sayfada aynı `POST /v1/jobs/pause|resume|stop`
uçlarını kullanır ve denetim hatalarını şeridin içinde gösterir.

Yoklama temposu işe göre uyarlanır: bir iş sürerken `1 sn`, hiç iş yokken `5 sn`
(boştayken her saniye istek atılmaz; bir iş başladığında bir sonraki turda hızlıya döner)
ve sekme yeniden görünür olduğunda anında bir tur yapılır. İş sürerken tamamlanan iş ile
geçen süreden doğrusal kalan süre tahmini (`~2 dk 20 sn kaldı`) gösterilir; tahmin en az
bir birim bitmeden ve iş bitmeden gösterilmez, duraklatılan işlerde süre dondurulur.

Analiz uçları (`/v1/identify`, `/v1/verify`, `/v1/process`, `/v1/diarize`, `/v1/emotion`,
`/v1/transcribe`, `/v1/embed`, veri kaynağı `/process`) ağır yerel model kodunu varsayılan
olarak **ayrı bir alt süreçte** çalıştırır (`api.inference_executor=subprocess`): bir segfault
veya CUDA abort API worker'ını öldüremez. Alt süreç `api.inference_timeout_seconds` (varsayılan
600 s) içinde bitmezse `504 INFERENCE_TIMEOUT`, sinyal/kötü çıkışla ölürse
`503 INFERENCE_CRASH` döner; yanıtlar `X-Request-ID` ile ilişkilendirilir. Alt süreç
başlatamayan ortamlar (ve deterministik testler) `api.inference_executor=inline` ile süreç içi
modu kullanır — yanıtlar iki modda da aynıdır. Eğitim ve canlı `WS /v1/stream` bu izolasyonun
kapsamı dışındadır (takip konusu).

`api.thread_budget` (varsayılan `null`) yerel thread havuzlarını (OpenMP/OpenBLAS/MKL) sınırlar;
`null` iken bütçe konteynerin cgroup/CPU affinity sınırından **otomatik** tespit edilir, böylece
çalıştırma komutuna makineye özgü `--workers`/thread argümanı vermek gerekmez. API süreci
otomatik bütçeyi NumPy yüklenmeden önce uygular (`api/__init__.py`); açık bir değer her analiz alt
sürecinin ortamında zorlanır. Tespit mantığı `speaker_recognition.resources` içindedir.

| `GET /v1/benchmarks/{id}` | Tek koşumun tam kaydını döndürür; detay sayfası bunu kullanır. |
| `DELETE /v1/benchmarks/{id}` | Koşum kaydını geçmiş klasörü altındaki `trash/` dizinine taşır (listelerden düşer). |
| `POST /v1/benchmarks/{id}/undelete` | Çöp kutusundaki koşum kaydını geri yükler. |
| `POST /v1/benchmarks/run` | Seçili veri setinde geçici metrik/eşik ayarlarıyla test çalıştırır; her manifest satırı tam bir kez koşulur (`testRuns`/`warmupRuns` artık yok sayılır). |
| `GET /v1/jobs/active` | Çalışan ağır işin (benchmark, batch enrollment, toplu analiz) canlı ilerleme anlık görüntüsü; boşta `{"active":false}`. `state` alanı `running\|paused\|cancelled`, `phase` alanı sayılan birimin ne olduğunu belirtir (`upload` = yüklenen dosya, `enroll` = kaydedilen konuşmacı, `analyze` = analiz edilen ses dosyası), `controllable` alanı ise işin checkpoint aldığını (yani duraklatma/durdurmanın gerçekten etkili olabileceğini) bildirir. |
| `POST /v1/jobs/pause` | Çalışan işi duraklatır (sonraki checkpoint'te bekler); meşgul değilse veya iş `running` değilse `409`. |
| `POST /v1/jobs/resume` | Duraklatılmış işi devam ettirir; meşgul değilse veya iş `paused` değilse `409`. |
| `POST /v1/jobs/stop` | İşi sonraki checkpoint'te iptal eder (`409 JOB_CANCELLED` ile kapanır); meşgul değilse `409`. |
| `GET /v1/benchmark-datasets` | Kullanılabilir manifestleri ve yerleşik hızlı doğrulamayı listeler. |
| `GET/POST /v1/data-sources` | Yerel veri kaynağı envanterini listeler veya kaynak ekler (`speakerIdPattern` opsiyonel). Liste, ek olarak benzetilmiş (sentetik) `active-database` (SQLite kataloğu) ve `library-store` (`paths.enrollment` altındaki saklanan referans kayıtları; `sourceType=library`, `enabled` alanı `store_reference_audio` yansıtır) girdilerini içerir — arayüzler bunları listenin geri kalanı gibi tüketir. |
| `GET /v1/data-sources/preview-speakers` | Yol+desen için benzersiz konuşmacı ve atlanan klasör önizlemesi (kök korumalı). |
| `POST /v1/data-sources/select-path` | Sistem dosya penceresiyle yerel klasör/SQLite yolu seçer; `api.allow_local_file_dialog=true` (varsayılan) gerekir. |
| `GET /v1/data-sources/browse` | `api.allowed_data_roots` içinde klasör/SQLite listesi; uzak veya headless istemciler için ek ucu. |
| `PATCH/DELETE /v1/data-sources/{id}` | Kaynağı yeniler, etkinleştirir veya envanterden kaldırır. |
| `GET /v1/data-sources/{id}/inventory` | Kaynaktaki kişi, profil ve ses dosyalarını listeler. |
| `POST /v1/data-sources/{id}/enroll` | Kaynaktan tüm/ilk N/seçili kişileri aktif kataloğa kaydeder. GSM kaynaklarında `gsmMode: "split"` kanal yerine diyarlaşarak kaydeder. |
| `POST /v1/data-sources/{id}/process` | Klasör kaynağındaki güvenli göreli yolla tekil ses işlemi yapar. |
| `POST /v1/data-sources/{id}/process-batch` | Klasör kaynağındaki güvenli göreli yollarla toplu analiz yapar (JSON: `operation`, `paths`; opsiyonel `speakerId`, `metric`, `allMetrics`). Kaynak kimliği URL'de verildiği için gövdede `source` aranmaz; sözleşme ve yanıt biçimi `/v1/analysis/batch` JSON gövdesiyle aynıdır (ince takma ad). |
| `GET /v1/library/recordings` | Aktif konuşmacı kataloğunun kayıt deposunda saklanan referans kayıtlarını listeler (`enrollment.store_reference_audio` açıksa); her konuşmacı için `sha256(kimlik)[:24]/model/…` altındaki korunan ses dosyalarını döner, kapalı/boşsa `storeReferenceAudio: false` ve boş liste. |
| `POST /v1/library/process` | `paths` ile verilen saklanan referans kayıtları üzerinde toplu analiz yapar (yollar yalnızca `paths.enrollment` kökü içinden kabul edilir); JSON gövdeye `source: {"type": "library"}` ekleyen ince takma addır, sözleşme `/v1/analysis/batch` JSON gövdesiyle aynıdır. |
| `GET /v1/data-sources/{id}/files` | Klasör kaynağındaki ses dosyalarını konuşmacıya göre gruplu listeler (çalma seçici için). |
| `GET /v1/data-sources/{id}/audio?path=…` | Klasör kaynağındaki göreli yolu doğrulayıp sesi MIME türüyle akıtır; `Range` istekleri (arama) desteklenir. |
| `POST /v1/playback/retain` | Yüklenen tekil sesi kısa ömürlü belirteçle saklar ve `playbackToken` döner. |
| `GET /v1/playback/{token}` | Saklanan yüklemenin ses içeriğini `api.playback_ttl_seconds` (varsayılan 1800 sn) boyunca sunar. |
| `POST /v1/index/rebuild` | Aktif, seçili-model profillerinden indeks kurma. |

Klasör kaynaklarında konuşmacı kimliği, köke göre **birinci seviye klasör adıdır**;
dosyalar ara alt klasörlerde (örn. VoxForge'daki `<kişi>/wav/*.wav`) serbestçe durabilir.
İstatistik kartındaki konuşmacı sayısı da aynı kuralı izler; kökte tek başına duran ses
dosyaları kişi sayılmaz ve envanterde `unassigned` grubuna düşer.

`<konuşmacı>-<tarih>-<kod>` gibi oturum klasörleri için kaynak kaydında opsiyonel
**konuşmacı deseni** (`speakerIdPattern`, regex) kullanılabilir: desen birinci seviye klasör
adına uygulanır, ilk yakalama grubu kişi kimliği olur ve eşleşmeyen klasörler envanterden,
istatistikten, enrollmenttan ve benchmark manifest üretiminden tamamen atlanır.
Desen, Kaynaklar sekmesindeki "Konuşmacı deseni" alanından canlı önizlemeyle
("Önizle" düğmesi) girilebilir; form altındaki hazır örnekler tek tıkla uygulanabilir:

| Klasör düzeni | Desen | Davranış |
|---|---|---|
| `kisi-20240115-ab12` | `^([^-]+)-\d{8}-[^-]+$` | VoxForge: 173 oturum → 60 kişi |
| `TR-kisi-20240115-ab12` | `^(?:[A-Za-z]{2}-)?([^-]+)-\d{8}-[^-]+$` | Dil önekini atlar |
| `kisi_oturum01` | `^([^_]+)_.*$` | Alt çizgi öncesi kimlik |
| `001-kisi` | `^\d+-(.+)$` | Sayısal öneki atar |
| Her klasör tek kişi | *(boş)* | Varsayılan davranış |

Aynı işi komut satırında yapan `scripts/generate_speaker_manifest.py` betiği,
benchmark/toplu-kayıt uyumlu CSV manifestleri ile yalnız yönetim amaçlı transkript
CSV'si (`-recordings.csv`, sesAtlas tarafından kullanılmaz) üretir.

### Ses çalar (kayıt dinleme)

Sayfalara gömülebilen paylaşılan bir ses çalar parçası vardır (`ui/audio_player.py`,
`sesatlasPlayer.play(url, label)`, `browse(sourceId)`, `playUploaded(token)`). Yerel
`<audio controls>` öğesiyle çalışır; alttan kayan çubuk sesi oynatır, seçici penceresi
veri kaynağındaki dosyaları kişiye göre gruplayıp tek tıkla dinletir. Yüklü seslerin
sonuç ekranında yeniden dinlenebilmesi için tekil işlem uçları (`/v1/identify`,
`/v1/verify`, `/v1/process`, `/v1/emotion`, `/v1/transcribe`, `/v1/diarize`) yanıta
`playbackToken` ekler; dosya `api.playback_ttl_seconds` süresince `/v1/playback/{token}`
üzerinden sunulur. Kaynaklar sekmesindeki "Dinle" düğmesi ve Analiz
sonuçlarındaki "Orijinal sesi dinle" düğmesi bu çaları kullanır.

Benchmark raporları koşum anındaki katalog anlık görüntüsünü (`report.catalog`: model,
kayıtlı kişiler, `coverage.expectedCount/enrolledOverlap/missingFromCatalog`) ve teşhis
alanlarını içerir: `decisionReasons` (bilinen satırların karar gerekçeleri), `perSpeaker`
(kişi başına sorgu/isabet/UNKNOWN/ortalama skor), `thresholdBlocked` (doğru kişi en iyi
adayken UNKNOWN dönen sorgular — eşik çok yüksekse burada görünür), `topConfusions`
(beklenen→dönen karışıklık çiftleri), `similarityStats` ve `failedFiles`. Kaynak
klasöründen üretilen manifestler tüm satırları `is_known=true` ile yazar; bu akışta
`unknownRejectionRate` ölçüm değildir ve arayüzde N/A görünür.

Veri seti listesi `data/manifests` ve etkin klasör kaynaklarından gelir; `*.example.csv`
dosyaları ile sentetik hızlı doğrulama girişi listede görünmez (`__builtin_smoke__` ucu
test/CLI kullanımı için çalışmaya devam eder). Dashboard'da eşik ve Top1–Top2 margin
girdileri seçilen metriğin kayıtlı profilinden otomatik dolar; değiştirilirse yalnız o
metriğin profili güncellenir.

## Canlı telefon akışı

WebSocket açıldığında sunucu beklenen biçimi `ready` mesajında bildirir. İstemci tam 4-byte
stereo frame'lerden oluşan binary parçalar gönderir. `{"type":"process"}` tamponu WAV kabına
alır, 16 kHz'e örnekler ve iki kanalı bağımsız işler; sonuçtan sonra tampon temizlenir.
`{"type":"reset"}` işlem yapmadan temizler, `{"type":"close"}` oturumu kapatır. Bu sürüm
chunk'ları kabul eder ancak model çıkarımı `process` komutunda toplu yapılır.

## Ayar endpointleri

- `GET /v1/config`: Çalışan config.
- `POST /v1/config/validate`: Pydantic doğrulaması; servis değiştirmez.
- `POST /v1/config/apply`: Yeni servisleri oluşturup süreç içinde atomik değiştirir.
- `POST /v1/config/save`: Ayarı çalışana uygular ve `.gui-local.json` dosyasına
  kalıcı yazar; bu yerel dosya Git'e eklenmez.

Sadece iki YAML dosyası dağıtılır: `config/base.yaml` (tam şema) ve `config/application-docker.yaml`
(Docker için `SPEAKER_DATA_DIR`/`SPEAKER_MODEL_DIR` relocation). Eski profiller artık
`config/base.yaml` üzerine CLI `--set key=value` (veya `--key.subkey value` sugar) override setleri
olarak tanımlanır; detaylar `docs/configuration-profiles.md` ve `Makefile` hedeflerinde. `extends:
base.yaml` özel dosyalar için hâlâ desteklenir; iç içe mappingler deep-merge edilir,
liste/scalar değerler override ile tamamen değiştirilir.

`api.allowed_data_roots`, veri kaynağı olarak kaydedilebilecek güvenilir dosya sistemi
köklerini sınırlar; varsayılan yalnız `data/` dizinidir. Kaynak ekleme, envanter, enrollment
ve benchmark veri seti yolları bu köklerin dışına çıkamaz. `api.allow_local_file_dialog`
varsayılan açıktır; Kaynaklar sekmesindeki "Dosya yöneticisi" düğmesi sistem penceresinden
yol seçtirir. Uygulamayı güvenilmeyen bir ağa açacaksanız bu anahtarı kapatın.
`api.playback_ttl_seconds` (varsayılan 1800), sonuç ekranlarında yeniden dinlenebilmesi için
yüklenen sesin geçici saklanma süresini belirler.
Her iki ayar da Ayarlar ekranından düzenlenip "Uygula"/"Kaydet" ile anında geçerli olur;
beyaz liste bir işlem sınırıdır ve yönetimi diğer yapılandırma alanları kadar güvenilir
istemsaydına (reverse proxy/özel ağ) bağlıdır.

Ana profil CAM++ ve `embedding.device=auto` kullanır. `auto`, aynı Python ortamındaki PyTorch
CUDA'yı gerçekten kullanabiliyorsa `cuda`, aksi halde `cpu` seçer. Ayarlardan embedding modeli
değiştirildiğinde önceki modele ait FAISS dosyası yeni modelin uyumlu SQLite profilleriyle yeniden
kurulur. Uyumlu profil yoksa model değişimi yine uygulanır, indeks boş başlar ve cevapta
`requiresEnrollment=true` döner; eski modelin embeddingleri yeni modele dönüştürülmez.

`emotion` grubu SER'yi, Base/Large model profilini, cihazı ve kayan pencere sürelerini yönetir.
Emotion2Vec skorları metin sentiment'i değildir; dört durumlu sentiment alanı akustik duygu
skorlarından türetilir.

`.gui-local.json` varsa sonraki başlangıçta otomatik tercih edilir (UI “Kaydet ve uygula” ile
oluşur). `SPEAKER_CONFIG` açıkça verilmişse her zaman o yol önceliklidir:

```powershell
$env:SPEAKER_CONFIG="config/base.yaml"
.\.venv\Scripts\python.exe -m uvicorn speaker_recognition.api.app:app `
  --host 127.0.0.1 --port 8000
# benchmark one-liner örneği
.\.venv\Scripts\python.exe -m speaker_recognition.cli.main --config config/base.yaml `
  --set app.mode=benchmark --set app.device=cpu --set embedding.provider=redimnet2 `
  --set search.backend=numpy --set search.metric=cosine benchmark --manifest data/manifests/test.csv
```

## Dış JSON sözleşmesi

Python modelleri `snake_case`, HTTP cevapları `camelCase` kullanır. Ham ses ve embedding loglanmaz.
Her isteğe `X-Request-ID` eklenir. Pipeline audio load, preprocessing, VAD, diarization,
embedding, search, decision ve total süreleri toplar.

## Hata eşlemesi

| Durum | HTTP |
|---|---:|
| Geçersiz ses, konuşma yok, enrollment doğrulaması | 422 |
| Speaker bulunamadı | 404 |
| Model/diarization kullanılamıyor | 503 |
| Model boyutu veya indeks metadata uyuşmazlığı | 409 |
| Upload boyutu aşıldı | 413 |
| Embedding döndürme config ile kapalı | 403 |

## Güvenlik sınırı

PoC'ta authentication yoktur. Sunucu `127.0.0.1` üzerinde veya güvenilen ağda çalıştırılmalıdır.
İnternete açmadan önce authentication, TLS, rate limit, audit, upload zararlı içerik kontrolleri
ve biyometrik veri saklama politikası eklenmelidir.
