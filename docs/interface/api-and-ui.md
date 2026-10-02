# REST API, web arayüzü ve yapılandırma

## Kalıcı arka plan işleri

Ağır analiz, kayıt ve toplu işler `data/` içindeki `jobs.db` SQLite tablosunda
`jobId`, `requestId`, durum, ilerleme ve hata snapshot'ı olarak saklanır. Aktif iş
`GET /v1/jobs/active`, son işler `GET /v1/jobs` ve tek iş ayrıntısı
`GET /v1/jobs/{jobId}` üzerinden okunur. `X-Request-ID` isteğiyle başlatılan işlerde
job snapshot'ında aynı `requestId` korelasyon anahtarı olarak yer alır. Duraklatma,
devam ettirme ve iptal mevcut kontrollerle çalışır; iptal edilen işin kalıcı durumu
`cancelled`, başarısız işin durumu `failed` olarak raporlanır. İş bitince `completed`
durumu ve mümkünse son hata metni saklanır; ses, embedding veya kimlik bilgisi
snapshot'a yazılmaz.

`sa_app.api.audit` logger'ı ayrıca her HTTP isteğini JSON audit kaydı olarak
yazar: `requestId`, method, path, status, duration ve mevcutsa `jobId` alanları
`X-Request-ID` ile korelasyon kurar. Kayıtlar istek/response gövdesi, ses, embedding
veya kimlik bilgisi içermez.

`api.auth_required` açıkken `/v1/*` istekleri `Authorization: Bearer ...` başlığıyla
korunur. Aynı koruma middleware'i bugün `/ui/*` sayfalarını da kapsar; tarayıcı
için ayrı session-cookie akışı bu aşamada yoktur. Token `api.auth_token_env` ile
belirtilen ortam değişkeninden okunur ve YAML'da saklanmaz. `/health`, `/ready`,
OpenAPI ve docs yolları public kalır.

`api.cors_origins` dolu olduğunda yalnızca listelenen origin'lere CORS yanıt
başlıkları eklenir. `api.rate_limit_requests` sıfırdan büyükse IP başına pencere
bazlı istek sınırı uygulanır; `OPTIONS` preflight istekleri sayılmaz ve limit
yanıtı `429 RATE_LIMITED` ile `Retry-After` başlığı döner. Varsayılan değerler
geliştirme/demo modunda bu kontrolleri kapalı tutar.

## Web ekranları

Web sunucusu artık operatör akışı için Jinja2 şablonları ve paketlenmiş statik
varlıkları kullanır. Büyük gezinme bağlantıları normal sunucu tarafı sayfa
istekleridir; HTMX yalnızca küçük envanter/parça güncellemeleri için kullanılır.
Pico CSS, HTMX ve Alpine.js sabit sürüm CDN bağlantılarından yüklenir. Node.js veya
bir frontend derleme adımı yoktur.

### Sol yan panel (birincil gezinme)

Birincil gezinme, `base.html` içinde başlık ve içerik arasında dikey bir **sol
panel** olarak durur. Panel on bağlantı listeler ve `ui.py` içindeki `_NAV_ITEMS`
sözlüğünden üretilir; şablon bağlantıları kendi yazmaz, böylece panel ile rotalar
birbirinden ayrılamaz. Her satır bir sat içi SVG simge ile görünür metin etiketini
birlikte gösterir — simge tek başına anlam taşımaz.

| Panel girdisi | Hedef |
|---|---|
| Çalışma alanı / Kaynaklar / Kayıt / Analiz / İşler / Katalog / Yönetim | `/ui/...` ekranları |
| Kaynak analizi | `/ui/source-analysis` |
| Konuşmadan metne | `/ui/analyze?operation=transcribe` |
| Duygu | `/ui/analyze?operation=emotion` |

Konuşmadan metne ve Duygu kendi ekranı olmayan iki **işlemdir**; analiz formunun
`operation` alanına derin bağlantı verirler. Bu yüzden `active_page` değerleri
`stt` ve `emotion`'dur: formu barındıran ekrana değil, istenen işleme işaret
ederler. Tanınmayan bir `?operation=` değeri reddedilmez, yok sayılır ve form
ilk seçeneğinde kalır. Kaynak seçme formu `operation` alanını gizli girdiyle
taşıdığı için derin bağlantı kaynak değiştirince kaybolmaz.

Kabuk iki sütunlu bir CSS grid'idir: `14.5rem` panel, kalanı içerik. `900px`
altında tek sütuna düşer ve panel yatay kaydırılabilir bir şeride dönüşür; yatay
sayfa taşması olmaz. Panel `sticky` olduğu için başlığı kaydırmak konumunu
kaybettirmez, sat yüksekliği 44px'tir. Pico'nun genel `nav` kuralları liste
öğelerini ortalar ve bağlantıları negatif payla liste dışına taşır; `app.css`
bunları panel içinde sıfırladığı için her satır aynı sol kenardan başlar ve
simgeler ile etiketler tek bir sütun gibi hizada kalır.

### Birincil operatör akışı

- `/` ve `/ui` 307 ile `/ui/workspace` adresine gider.
- `/ui/workspace`: kaynak → kayıt → analiz sırasını gösteren yeni server-rendered
  çalışma alanı. Başlıkta birincil eylemin yanında kaynak hazırlığı (`Kaynak: n/m hazır`)
  ve katalog kapsamı (`Katalog: kapsanan/toplam konuşmacı`) gösterilir; kapsam runtime
  kiralanamazsa `Katalog: okunamadı` ile geri düşer. Bir yapılandırma uyarısı varsa
  (`source_warning`) iş akışının altında sayfa düzeyinde uyarı olarak gösterilir. Izgaradaki
  kart, dayanıklı depodaki
  sonuç taşıyan en yeni tamamlanmış işe bağlantı verir; böylece operatör İşler'i açmadan
  kaldığı yerden devam edebilir. Tamamlanmış sonuç yoksa kart İşler'e yönlendiren boş
  durumu gösterir. Eski "İlk kontrol" kartı kaldırıldı: ✓/→ işaretleri hiçbir gerçek durumu
  yansıtmıyordu; kurulum durumu canlı hazırlık sayıları ve iş akışı adımlarıyla taşınır.
- `/ui/sources`: izinli veri köklerinden klasör/SQLite kaynağı ekleme, düzenleme,
  yenileme, etkinleştirme, kaldırma ve envanter önizleme ekranıdır. Formlar JavaScript
  olmadan da POST edilebilir; HTMX etkinse liste parçası yenilenir. İzinli kök
  gezgini dizinleri **ve dosyaları** listeler; hiçbir girdi filtrelenmez (gizli
  dosyalar ve sembolik bağlantılar dahil, her uzantı görünür), dizinler önce gelir.
  Gezginin üst klasöre çıkan ve kök listesine dönen gezinme okları ile düzenlenebilir
  bir yol alanı vardır; alanı yazıp **Git**'e basmak yeni konumu yükler. Klasör ve
  veritabanı seçimleri JavaScript ile forma yol taşıyabilir; JavaScript olmadan form
  yolu doğrudan düzenlenebilir. Kayıtlı kaynak satırında ad, yol, tür, klasör düzeni
  ve konuşmacı desenini değiştiren bir **Düzenle** formu, envanteri yeniden tarayan
  bir **Yenile** düğmesi ve mevcut etkinleştir/devre dışı bırak/kaldır eylemleri
  bulunur (`DataSourceRegistry.update` ile aynı doğrulama). HTMX doğrulama hataları
  da liste parçası içinde gösterilir; JavaScript olmadan tam sayfa form yanıtı
  kullanılır. Gezginler aynı güvenli kök doğrulamasını kullanır; kaynak güvenlik
  kontrolü mevcut `api.allowed_data_roots` ve `/v1/data-sources` mantığını yeniden
  kullanır.
- `/ui/enroll?source=<id>`: kaynak envanterinden tüm, ilk N veya seçili
  konuşmacıları arka planda kaydeder; GSM kaynaklarında rol/kanal ve split
  kayıt modlarını destekler. Yönetilen **klasör** kaynaklarında sayfa ayrıca
  kaynağa özel bir **kayıt filtresi hızlı takımı** sunar (asgari süre, asgari
  dosya boyutu, azami süre, süre aşımı politikası ve baş/son kırpma penceresi).
  Boş bırakılan alanlar genel `audio` yapılandırmasını izler; kaydedilen değerler
  kaynağın kayıt kaydında saklanır ve o kaynaktan başlatılan kayıt koşularına
  uygulanır (standart `enrollment.effective_audio_config` kıvrımları — katı filtre
  tabanı ve zorunlu kuyruk penceresi — yine üstte geçerlidir). Kart, form
  değerlerinin o koşuda ne yapacağını **canlı bir önizleme** ile gösterir; önizleme
  `POST /ui/partials/enroll/filter-preview` parçasından gelir ve kayıt eşikleri
  kartındaki etki satırlarını yeniden kullanır. Önizleme, hızlı takım formunun
  **içinde** yer alan ayrı bir `hx-post` olduğu için `hx-target="this"` taşır:
  HTMX iç içe bir öğeye ata `hx-target` değerini geçirir, form ise bölgenin
  tamamını hedeflediği için (kaydetme sonrası kartın geri gelmesi için) önizleme
  yanıtı `innerHTML` ile bölgenin kendisini değiştirir ve kartı, alanlarını ve
  kaydetme düğmelerini sayfa yüklendikten bir an sonra silerdi.
  Kaydetme/sıfırlama `POST
  /ui/enroll/filters` ucuna gider: HTMX etkinse filtre bölgesi sonuç bildirimiyle
  **yerinde değişir** (sayfa yeniden yüklenmez; bölge kayıt kaydındaki gerçek
  değerlerle geri çizilir), JavaScript yoksa klasik PRG yönlendirmesi geçerlidir.
  Hızlı takım kayıt kaydında durduğu için `/v1/data-sources/{id}/enroll` JSON
  koşusu da onu devralır.
  Kayıt koşusu da `/ui/jobs` sayfasına yönlendirmez: HTMX ile form
  `#enroll-job-region` bölgesine gönderir, bölge kendi kendini değiştirir
  (`hx-swap="outerHTML"`) ve sayfa yenilenmez; seçilen kapsam ve filtreler
  formda kalır. İş kartı bölge içinde kendi akışını tamamlar, böylece kaydın ne
  yaptığını okuyup aynı kaynaktan bir sonraki koşuyu hemen başlatabilirsiniz.
  Reddedilen gönderimler de aynı bölgeyi 422/409 ile değiştirir. JavaScript
  yoksa klasik PRG geçerlidir: 303 ile yine bu sayfaya,
  `?source=<id>&job=<id>&notice=queued` ile dönülür; `job` sorgusu iş kartını bu
  sayfada da gösterir. Kayıt filtresi hızlı takımı, koşunun hangi kayıtları
  alacağını belirlediği için kayıt formundan önce gelir; başlat düğmesine geçmeden
  önce okunacak yerde durur. Konuşmacı listesindeki her kimlik, kayıtlı olduğu hâlde
  `/ui/speakers/{id}` detay sayfasına bağlanır — bağlantı `<label>`in **dışında**
  durur, çünkü bir `<label>` içine gömülü bağlantı sarmaladığı denetimi de tetikler
  ve kaydı okumak konuşmacıyı bir sonraki koşuya dahil ederdi.
- `/ui/analyze?source=<id>`: kaynak içinden göreli bir ses dosyası seçerek
  `identify`, `verify`, `process`, `emotion` veya `transcribe` işlemini başlatır.
  İşlem seçimi bir `<select>` değil, her kartında işlemin adı ve tek satırlık
  açıklaması bulunan **radyo kartları**dır (native `fieldset`/`radio`; seçilen kart
  kardeş seçicilerle vurgulanır, radyo girdisi erişilebilirlik ağacında kalır).
  Bir işlem genelde aynı kayıt üzerinde sıralı bir adımın parçası olduğundan koşu
  `/ui/jobs` sayfasına yönlendirmez: HTMX ile form `#analysis-job-region` bölgesine
  gönderir, bölge kendi kendini değiştirir (`hx-swap="outerHTML"`) ve sayfa
  yenilenmez; seçilen dosya, işlem, metrik ve konuşmacı kimliği formda kalır, yani
  sonraki koşu için yeniden seçilmez. İş kartı kendi akışını (`data-job-stream`,
  terminal durumda `/ui/partials/jobs/{id}`) bölge içinde tamamlar.
  Reddedilen gönderimler de aynı bölgeyi 422/409 ile değiştirir, bu yüzden hata
  formun yanında okunur ve form kaybolmaz. JavaScript yoksa klasik PRG geçerlidir:
  303 ile yine bu sayfaya, `?job=<id>&notice=queued` ile dönülür; `job` sorgusu
  iş kartını bu sayfada da gösterir, `operation` seçimi korur.
   **İşleme bağlı alanlar yalnızca işin okuduğu yerde sunulur.** Hangi isteğe bağlı
   girdinin hangi işlemde okunduğu tek yerde, `sa_app.api.analysis` içindeki
   `ANALYSIS_OPERATION_FIELDS` sözlüğünde tanımlıdır: `metric` yalnızca `verify` ve
   `process` tarafından okunur, `speaker_id` yalnızca `verify` tarafından. `identify`
   dört metriği koşulsuz değerlendirir (`identify_metrics`), `emotion` ve `transcribe`
   ise embedding karşılaştırması yapmadığı için metriği hiç okumaz; bu üç işlemde
   metrik denetimi gizlenir, çünkü koşuyu değiştirmeyen bir denetim vaat etmek
   yanıltıcıdır. `speaker_id` serbest metin değil, **aktif model için profili olan
   katalog konuşmacılarının `<select>` listesidir**; doğrulama
   `get_profile(speaker_id, model_key)` çağırdığı için yalnızca bu değerler
   çalışabilir. Sayfa açık kaldığı sırada katalog değişmişse (konuşmacı birleştirilmiş
   ya da silinmiş) gönderim 422 ile form hatası olarak reddedilir.
   Gizli denetimler DOM'da durmaya devam eder ve gizli olmak değerlerini
   göndermeyi engellemediği için yönlendici okumadığı alanları düşürür
   (`operation_reads_field`); aksi hâlde `metric=hamming` görünmeyen bir değer
   olarak iş kaydına yazılırdı. Alanların görünürlüğü kayıt formundaki `scope-field`
   deseninin aynısıdır: `:has()` destekleyen motorlarda `data-op` listesine göre
   yalnızca ilgili alan gösterilir, desteklemeyen motorlarda her denetim görünür
   kalır ve form çalışmaya devam eder.
   Dosya seçici **arama yapılamayan** bir `<select>` olduğu için büyük bir kaynakta
   kısmen listeler: `source_audio_choices` seçenekleri `AUDIO_CHOICE_LIMIT` (1000)
   ile sınırlar ve kaynağın toplam dosya sayısını birlikte döner. Liste kısaldığında
   sayfa "İlk N dosya listeleniyor; kaynakta M ses dosyası var" der; sessizce kısaltılmış
   bir liste, kaynakta başka kayıt yokmuş gibi görünürdü.
- `/ui/source-analysis?source=<id>`: klasör kaynağındaki kayıtların **süre ve boyut
  dağılımını** ölçer (dosya başına yalnızca başlık okuma, kod çözme yok). Süre ve
  boyut artık **tek bir histogram kartında** sunulur; kart üzerindeki düğme grafiği
  iki metrik arasında değiştirir ve iki veri dizisi tek bir sunucu tarafı yük
  içinde taşınır. Her metrik için istatistikler (en kısa, medyan, ortalama, %90,
  en uzun), tembel yüklenen Chart.js çubuk grafiği ve JavaScript olmadan da okunan
  tablo düşüşü bulunur (etkinleştirme çalışmazsa iki tablo da görünür kalır).
  Dağılım kartı, alt klasör gezinme kartının **üstünde** durur: kayıt istatistikleri
  önce okunur, klasör taraması ikincildir.
  `&path=<alt-klasör>` verildiğinde tarama yalnızca o alt klasöre kapsanır: sayfa
  kökten geçerli klasöre inen bir **kırıntı yolu** ve tıklanabilir **alt klasör
  listesi** (her biri dosya sayısıyla) gösterir; bir klasöre tıklamak yalnızca o
  alt ağacı yeniden tarar ve `..` içeren kaçış denemeleri reddedilir. Liste, dar
  **çok sütunlu** (2-4 sütunluk kompakt karo) bir ızgaradır; birden çok sayfaya
  yayılacak kadar uzunsa (sayfa başına 36) alt kısımda `&page=` bağlantıları taşıyan
  sayfalama çubuğu çıkar; sayfa/toplam sayı mevcut `source` ve `path` kapsamını
  korur, klasör veya kırıntı bağlantısı sayfayı başa döndürür ve geçersiz sayfa
  istekleri en yakın gerçek sayfaya sabitlenir. Klasör, kırıntı ve sayfalama
  bağlantıları HTMX etkinken kaynak seçicinin **altındaki bölgeyi yalnızca yerinde
  değiştirir** (adres çubuğu `hx-push-url` ile ilerler); JavaScript yoksa aynı
  bağlantılar normal tam sayfa gezinmesidir. **Kayıt
  eşikleri** kartı, geçerli kayıt yapılandırması
  (`enrollment.effective_audio_config`: minimum süre/boyut, azami süre politikası,
  kuyruk/kafa kırpma penceresi) ile dağılımı karşılaştırır: kaç kayıt atlanır,
  reddedilir veya kırpılır, kayıtların ne kadarı kırpma penceresinden kısadır.
  Kırpma penceresi etkinken azami süre politikası uygulanmaz (`AudioPreprocessor`
  pencereyi önceliklendirir); uç nokta bu durumda `overMaxDuration` alanını `null`
  verir ve kart bunu "uygulanmaz" olarak gösterir. Kayıtların çoğu bir eşiğin
  altındaysa (≥%50) sayfa düzeyinde uyarı gösterilir; bu,
  örneğin çoğu kaydı bir dakikanın altındaki bir kaynakta 120 saniyelik katı filtre
  tabanının yanlış seçim olduğunu gösterir. Aynı toplam veri `GET /v1/data-sources/{id}/analysis`
  ucundan JSON olarak da alınır.
- `/ui/jobs`: kalıcı iş geçmişi, terminal sonuçları, ilerleme kontrolleri ve CSV
  dışa aktarımını sunar. Çalışan kartlar SSE akışı (`/ui/jobs/{jobId}/events`) üzerinden
  yalnızca **bildirim** alır: iş terminal duruma geçtiğinde kart yeniden yine sunucu tarafından,
  aynı HTMX parça ucundan çizilir (parça JavaScript içinde yeniden uygulanmaz). Akış açılamaz
  ya da koparsa kart otomatik olarak 1 saniyelik HTMX yoklamasına döner, böylece itme kanalı
  olmadığında ilerleme donmaz. JavaScript kapalıyken kartta **Durumu yenile** bağlantısı
  bulunur, yani ilerleme için JavaScript zorunlu değildir. Terminal duruma geçen
  bir işin kartında ilerleme çubuğunun hemen altında **sonuç özeti** yer alır:
  kayıt koşularında işlenen aday ses kaydı, yeni konuşmacı, mevcut kataloğa eklenen
  konuşmacı ve atlanan konuşmacı sayıları; tek dosyalık `process`/`identify`
  koşularında ise bulunan konuşmacı ile bunların katalogla eşleşen/bilinmeyen
  dağılımı. Böylece sonuç yalnızca açılır ham JSON içinde kalmaz. Özet
  `BatchEnrollmentResult` toplamlarından (`totalFiles`, `newCount`,
  `existingCount`) veya `ProcessingResult.speakers[]` kimliklerinden türetilir;
  toplanacak bir sayısı olmayan sonuç biçimlerinde (`verify`, `emotion`,
  `transcribe`) hiç gösterilmez.

- **Tema anahtarı:** başlıkta 44 px'lik bir düğme bulunur ve `aria-pressed` ile koyu temanın
  etkin olup olmadığını bildirir; etiket düğmenin sıradaki eylemini ("Koyu temaya geç" /
  "Açık temaya geç") söyler. Seçim `sesatlas-theme` ile `localStorage`'da saklanır ve
  `data-theme` olarak `<html>` üzerine yazılır. Henüz seçim yapılmadıysa sayfa işletim
  sisteminin `prefers-color-scheme` tercihini izler ve tercih çalışma sırasında değişirse
  temayı günceller. **Karanlık palet iki tetikleyiciyle de çalışır:** işletim sistemi
  tercihi (JavaScript olmadan da geçerlidir) ve açık seçim; paletin renkleri `--dark-*`
  özel değişkenlerinde tek yerde durur, açık bir "light" seçimi her zaman işletim sistemini
  yener. Ağır iş slotu **tektir** ve ikinci
  bir iş kuyruğa alınmaz, açık bir 409 ile reddedilir; arayüz bu durumda İngilizce
  `JobBusyError` metnini değil, slotu kimin ve hangi dosyayı doldurduğunu söyleyen Türkçe bir
  mesajı gösterir ("Tek ağır iş slotu şu anda dolu: analiz · alice/two.wav çalışıyor…") ve
  iş şeridi "tek slot" notu taşır. Kuyruğa alma, bekleme listesi veya "sıranız 2" gibi bir
  mekanizma bilinçli olarak yoktur.
  Terminal sonuç kartı, sunucunun gömülü gönderdiği sonuç yükünü okuyarak dört görünüm
  çizer: **ses dalgası** (wavesurfer, isteğe bağlı), **konuşmacı zaman çizelgesi**,
  **eşleşme skoru grafiği** (Chart.js, isteğe bağlı) ve **sonuç tabloları**. Sonuç blokları
  geniş ekranlarda iki sütuna dizilir: sol tarafta sonuç sütunu (kimlik göstergesi, skor
  grafiği, eşleşme tablosu, duygu bölümü), sağ tarafta yüksekliği sınırlı **konuşma metni**
  sütunu; dar ekranlarda ya da taraflardan biri yoksa tek sütuna iner (`auto-fit` ızgarası,
  boş sütun bırakmaz). DOM sırası sonuç-önce-metnidir, böylece klavye odağı ve okuma sırası
  görsel sırayla aynıdır. Konuşmacı
  zaman çizelgesi `speakers[].segments[]` (ya da `diarize` işleminin `segments[]`)
  başlıklarını ses süresine göre yüzde konumlanmış, her biri metin etiketi ve zaman
  aralığı taşıyan şeritler olarak çizer; `SPEAKER_00` gibi içsel etiketler
  "Konuşmacı 1" biçiminde okunur, kimlik varsa onun adı gösterilir. Zaman çizelgesi
  yalnızca sunucu yükünü ve yerel `<audio>` süresini kullandığı için dalga formu
  kütüphanesi yüklenemese de görünür kalır (obey_UI kural 3).
  Eşleşme sonuçları her işlem için tek bir satır listesine normalize edilir
  (`speaker_results` filtresi): çok metrikli `identify` `results[]`, `process`
  `speakers[]`, çıplak aday sonucu `candidates[]` zarfını, `verify` ise listediz düz
  `{speakerId, decision, similarity, threshold}` zarfını döndürür ve tek satıra
  katlanır. Böylece hem **kimlik
  göstergesi** hem de eşleşme tablosu yalnızca `process` ile sınırlı kalmaz; daha önce
  `identify` sonucu arayüzde yalnızca ham JSON olarak görünüyordu, `verify` kararı ise
  yalnızca katlanmış ham JSON ayrıntısında kalıyordu. Göstergenin yayı
  `similarity_pct` ile -1..1 benzerlik ölçeğinden 0–100'e kırpılır ve **tamamen sunucuda**
  çizilir: yay dekoratiftir (`aria-hidden`), gerçek erişilebilir içerik kimlik, ham skor ve
  karar metinleridir; bu nedenle ne kütüphane ne de JavaScript gerektirir.
  `transcribe` işleminin sonucu ayrıca **konuşma metni** bloğu olarak listelenir:
  `transcript.segments[]` kayıtları 0,6 saniyelik boşluk eşiğine göre konuşma
  parçalarına gruplanır (Jinja filtresi `utterances`, zaman biçimi `timestamp`) ve her
  satır, oynatıcıyı ilgili saniyeye taşıyan gerçek bir `<button>` olur; ses dalgası
  mevcutsa `timeupdate` köprüsüyle birlikte ilerler. `TranscriptSegment` yalnız başlangıç,
  bitiş, metin ve güven taşıdığı için iki sütunlu "müşteri/temsilci" sohbet düzeni bu
  yükten türetilemez; bu, ekran değil veri eksiğidir.
  Duygu sonuçları (`emotion` işlemi ya da `process` içine gömülü hâli) **Duygu analizi**
  bölümünde gösterilir: başlıkta baskın duygu ve sentiment rozeti, altında zaman damgalı
  pencere listesi. Kayıt süresine hizalı **duygu şeridi** (pencere renkleri: yeşil pozitif,
  kırmızı negatif, gri nötr) bölümün içinde değil, medya bloğunda konuşmacı zaman
  çizelgesinin hemen altındadır: iki şerit aynı zaman ölçeğini paylaştığı için kimin ne
  zaman konuştuğu ve nasıl hissettiği tek bakışta görünür. Konuşma bulunmayan pencerelerin
  özeti olmadığı için listede yer almaz. Şerit de konuşma metni gibi yalnızca sunucu yükü
  ile yerel ses süresine dayanır, isteğe bağlı kütüphane gerektirmez.
- `/ui/catalog`: konuşmacı kataloğu, arama/filtreleme, referans işlemleri ve
  bütünlük/coherence özetini sunar.
  **Arama yazdıkça filtreler.** Araç çubuğu hâlâ düz bir GET formudur, yani
  JavaScript yoksa "Filtrele" (ya da Enter) aynı filtrelenmiş sayfayı verir; HTMX
  etkinkse aynı alanlar `#catalog-speakers-region` bölgesini değiştirir. Yazma
  `input delay:300ms` ile kısılır, Enter ve "Pasif kayıtları göster" anında
  tetikler; kısaltma yoksa her tuş bir sunucu sorgusu olurdu. HTMX isteği
  `speakersOnly=1` taşır ve **yalnız konuşmacı tablosunu** döndürür: bütünlük kartı
  ve yinelenen kayıt denetimi tuş başına yeniden çizilmez, denetim ise her konuşmacıyı
  tüm katalogla karşılaştırdığı için ekranı donduran asıl maliyettir. Bu bayrak
  olmazsa uç nokta tüm sayfayı döndürür ve bölgenin içine ikinci bir sayfa yuvası
  gelir. Bölge `partials/catalog_speakers.html` parçasıdır; `catalog.html` onu
  `{% include %}` ile kendi içine alır, böylece arama sonucu ile sayfanın ürettiği
  işaretleme aynıdır. Başlık, filtre varken toplamı da bildirir (`1 / 60
  konuşmacı`) — yalnız eşleşen satırı saymak, katalogun kendisi kadar büyük
  görünürdü. Eşleşme bulunmayan bir arama boş katalogtan ayrı bir yanıt verir
  (`cat.nomatch.*`). Toplu işlem araç çubuğundaki "Tümünü seç" / "Seçimi kaldır"
  düğmeleri tablodaki onay kutularının tamamını işaretler/kaldırır (canlı arama
  bölgesi değiştikçe yeniden bağlanırlar) ve yalnızca süzgecin bıraktığı satırlar
  üzerinde çalışırlar, yani önce daraltıp sonra o küme içinden toplu silme/geri
  açma yapmak mümkündür. Kayıt ekranının "Listeden seç" seçicisi de aynı düğme
  çiftini kullanır.
- `/ui/speakers/{id}`: **tek konuşmacının kayıt kökeni**. Katalog "hangi referansları var"
  diye cevaplar; bu sayfa geri kalanını verir: kimlik, model başına profil durumu,
  **kullanılan kayıtlar** (dosya adı *ve* kaynak köküne göre yol, kanal, süre, aktivite,
  kırpılma, kalite, eklenme zamanı, aktif/seçilmemiş), **kayıt ayarları** (konuşmacının en
  son referansının kendi `extraction_config` değerleri güncel yapılandırmanın yanında,
  farklı olanlar işaretli), **kayıt koşuları** (her koşunun çözülmüş ayarları ve bu
  konuşmacıdaki sonucu) ve **atlanan kayıtlar** (koşunun verdiği gerekçeyle; iş kaydı
  kaybolduktan sonra da kalır). Bilinmeyen kimlik 404 döner; pasif konuşmacı bir uyarıyla
  çizilir. Kayıtlı yol bir anlık görüntüdür: dosya taşınmış ya da kaynak kaldırılmışsa
  sayfa bağ değil düz metin gösterir, ve kayıtlı bir kaynaktan gelmeyen referans "kayıtlı
  bir kaynaktan değil" der. Panel `catalog` girdisini işaretler (operatör oradan gelir).
  Sayfa katalogdaki satır içi referans kartından, kayıt ekranındaki konuşmacı
  listesinden ve biten bir kayıt işinin sonucundan açılır.
- `/ui/catalog?duplicates=1`: katalogdaki **yinelenen konuşmacı denetimi**. Denetim her
  konuşmacı imzasını katalogla karşılaştırdığı için (her kişi `dedup_top_k` aday sorgusu)
  varsayılan sayfa çiziminde çalışmaz; operatör "Yinelenenleri denetle" düğmesiyle
  istediğinde çalışır. Sonuç, eşiği ne olursa olsun tek bir sıkı tabloda gelir: her benzerlik
  çifti bir satır, benzerlik skoru ve iki tarafın konuşmacı kimliği, adı ve referans sayısıyla.
  Eşikler yalnızca "tür" rozetini ayırır (`otomatik birleştirilebilir` / `öneri`).
  - **Dinleyerek karar**: her satırın iki tarafında o konuşmacının **kayıt sırasında saklanan
    referans sesi** çalınır (`/ui/catalog/speakers/{id}/reference-audio/{dosya}`), böylece
    operatör eşleşmeyi kulakla doğrular. Bir konuşmacının birden çok saklanmış kaydı varsa
    yanında açılır liste bulunur. Ses, `enrollment.store_reference_audio` açıkken kaydedilir;
    kapalıysa ya da dosya yoksa satır oynatıcı sunmaz, "ses kaydedilmemiş" der. Birleştirme
    sonrası yutulan konuşmacının satırı silindiği için saklı sesi artık sunulmaz.
  - **Benzerlik süzgeci**: "En az benzerlik" alanı `minScore` GET parametresiyle satırları
    gerçekten gizler — yalnızca onay kutularını temizlemez. **Otomatik** değeri
    `duplicate_score_threshold` (0.95), yani dedüktörün kendi "birleştirilebilir" dediği
    eşiğidir: varsayılan görünüm yalnızca o eşiğin üstündeki kümeleri gösterir, zayıf
    öneriler tek tıkla incelenebilir ama geri alınamaz bir toplu birleştirmeye önceden
    işaretlenmiş gelmez. Değer 0–1 aralığına kırpılır; sayı olmayan bir `minScore` sessizce
    otomatik değere düşer. Süzgeç bir GET formudur, birleştirmeyi asla göndermez ve
    birleştirme formunun dışındadır (HTML iç içe form'a izin vermez).
  - **Toplu seçim**: her satırda onay kutusu vardır ve "Seçilenleri birleştir" işaretlenen
    çiftleri tek adımda birleştirir. "Tümünü seç" / "Seçimi kaldır" yalnızca süzgecin
    bıraktığı satırlar üzerinde çalışır, böylece önce daraltıp sonra o küme içinden
    toplu seçmek mümkündür; seçim sayacı canlı olarak güncellenir. Birbirine bağlı
    satırlar (A~B ile B~C gibi) tek bir gruba toplanır, çünkü birleştirme yıkıcıdır: bir
    konuşmacı yutulduğunda silinir, bu yüzden ikinci birleştirme silinmiş kimliğe
    düşerdi. Her grupta en çok referansı olan konuşmacı korunur (eşitlikte sözlüksel sıra) —
    dedüktörün kanonik kuralıyla aynı. Ayrıca "Tüm adayları birleştir" tüm grupları tek
    düğmeyle birleştirir.

  Süzgeç eşiğin üstünde hiç eşleşme bırakırsa kart "bu benzerlik değerinin üzerinde
  eşleşme yok" der ve otomatik değere dönüş yolu sunar — katalogu temiz diye bildirmez.

  Birleştirme sonrası referanslar taşınır, birebir yinelenen ses atılır, centroid'ler ve
  aktif referans seti yeniden hesaplanır ve arama indeksi bir kez yeniden kurulur. Denetim
  yapılandırmada kapalıysa kart bunu söyler ve birleştirme düğmeleri sunmaz.
  **Yıkıcı her katalog işlemi onay ister.** Birleştirme, konuşmacı silme ve referans
  kaydı silme geri alınamaz olduğu için `hx-confirm` ile ayrı bir onay adımı taşır
  (ses kayıtları taşınır, ayrı konuşmacılar katalogdan çıkar); kaynak kaldırma
  (`hx-confirm` ile `src.remove_confirm`) zaten onaylıyordu. Toplu katalog çubuğu silme
  ve geri açma düğmelerini ayrı düğmelere ayırır: yalnızca silme onay ister, geri açma
  tek tıkla kalır.
- `/ui/admin/settings`, `/ui/admin/settings/advanced`, `/ui/admin/benchmarks` ve
  `/ui/admin/system`: operatör akışından ayrılmış yönetim alanlarıdır. Ayarlar çalışma
  zamanına uygulanır; benchmark ekranı geçmişi koşu başına model, dosya sayısı ve skor
  sütunlarıyla listeler, silme ve geri alma yönetir (koşu başlatma kontrolleri ayrı bir
  servis sözleşmesi olarak ertelenmiştir); her koşum `/ui/admin/benchmarks/{id}`
  detay sayfasını açar: skorlar, koşum ayarları (anahtar değerler + tam yapılandırma),
  veri kapsamı, konuşmacı bazlı sonuçlar, karışanlar, okunamayan dosyalar ve ham rapor.
  Sistem ekranı veritabanı, model, arama ve isteğe bağlı servis durumunu gösterir.
- Ayarlar alanı iki alt sekmedir. **Servis ayarları** (`/ui/admin/settings`) sık kullanılan
  dokuz anahtarı düzenler; **gelişmiş ayarlar** (`/ui/admin/settings/advanced`) ise şemanın
  tamamını düzenler. Alt sekmeler düz bağlantılardır, JavaScript gerekmez.
- **Kayıt süresi her kayıt listesinde görünür.** Süre iki ayrı kaynaktan gelir ve
  arayüz hangisinin geçerli olduğunu ayırt etmez:
  - **Diskten okunur (ses dosyası olan kayıtlar)**: analiz ekranındaki dosya seçici, kayıt
    ekranındaki konuşmacı listesi, kaynak başına envanter parçası ve kaynak analizi
    alt klasör listesi. `soundfile.info` yalnızca **başlık** okur, ses çözmez; değer her
    istekte günceldir ve saklanmaz. `DurationProbe` istek boyunca önbelleğe alır, bu yüzden
    aynı ağacı iki kez gezen bir sayfa (kaynak analizi taraması ve alt klasör listesi) dosya
    başına tek başlık okuması yapar. Bu süzgeç isteğe bağlıdır: süre istenmeyen çağıranlar
    (yol çözümleme, toplu iş) dosya başına başlık okumaz.
  - **Veritabanından okunur (kayıt sırasında saklanan konuşmacılar)**: katalog konuşmacı
    tablosunun süre sütunu, `speaker_references.speech_duration_seconds` toplamıdır. Kayıt
    sırasında saklanan sesin kendisi tutulmadığı için (bkz. `store_reference_audio`) bu,
    katalogun bildirebileceği tek uzunluktur; tüm modellerin toplamıdır.

  Okunamayan bir dosya **sıfır saniye olarak değil "—" olarak** gösterilir: başlığı
  çözülemeyen bir kayıt, uzunluğu sıfır olan bir kayıt değildir. Toplamlar hesaplanırken
  okunamayan dosya sayısı ayrı tutulur, böylece eksik bir toplam eksiksiz gibi bildirilmez.
- Uygulama sayfayı yeniden yüklemez: HTMX etkinse ilgili form bölgesi sonuç bildirimi ve
  geçerli değerlerle **yerinde değişir**; gelişmiş bölge yol özet kartını da içerir çünkü
  şema o yolları değiştirebilir. Reddedilen başvuru yazılan değerleri geri yansıtır,
  başarılı başvuru yapılandırmadaki gerçek değerleri gösterir. JavaScript yoksa her iki
  ekran da PRG yönlendirmesiyle çalışmaya devam eder.

### Arayüz dili

- `/ui/lang/{tr|en}?next=<yol>`: `sesatlas-lang` çerezini bir yıl (`SameSite=Lax`) ayarlar ve
  303 ile `next` adresine döner. Başlıktaki iki bağlantıdan çalışır; JavaScript gerekmez.
  `next` yalnızca aynı kökenli mutlak yol olarak kabul edilir; dış adres ve `//` ile
  başlayan hedef yok sayılıp `/ui/workspace` kullanılır. Bağlantı, bulunulan sayfanın
  adresini yüzde-kodlamalı taşır; ham bırakılırsa ilk `&` sonrası parametreler bağlantının
  kendi sorgusuna sayılıp yolda kaybolacağından `?operation=verify&source=…` gibi filtreli
  bir sayfa dil değişiminden sonra aynı durumda geri açılır.
- Çerez yoksa `Accept-Language` başlığındaki ilk desteklenen etiket, o da yoksa Türkçe
  kullanılır.
- Tema seçimi **ilk boyamadan önce** uygulanır. `app.js` `defer` ile yüklendiği için
  ayrıştırma bittikten sonra çalışır; o ana kadar `<html>` üzerinde `data-theme`
  olmaz ve koyu palet `@media (prefers-color-scheme: dark)` ile devreye girer. Yani
  işletim sistemi koyu, saklanan seçim açık olduğunda her sayfa yenilemede önce
  koyu boyanıp sonra açığa dönüyordu. `base.html` içinde, stillerden sonra ve
  **defer olmayan** kısa bir betik `localStorage`'daki tek anahtarı okuyup
  `data-theme` ayar; anahtar `app.js` içindeki `THEME_KEY` ile aynıdır ve ikisi
  birlikte değişmelidir. Depolama erişimi kapalı bir tarayıcıda öznitelik hiç
  ayarlanmaz ve medya sorgusu her zamanki gibi geçerlidir.
- Yalnızca sunum katmanı çevrilir: gezinme, başlıklar, form etiketleri, butonlar, tablo
  başlıkları, durum/boş durum metinleri, hata ve başarı bildirimleri ile `aria-label`,
  `title` ve `alt` metinleri. API yolları, alan adları, yapılandırma anahtarları ve
  değerleri, iş `kind`/`state` değerleri, konuşmacı türleri (`HUMAN`, `ROBOT`) ve CSV
  başlıkları İngilizce kalır; bunları okuyan betikler ve API istemcileri bozulmamalıdır.
  Operatörün girdiği veri (kaynak adları, yollar, konuşmacı görünen adları) çevrilmez.
- Katalog `src/sa_app/ui/i18n.py` içinde `CATALOG` sözlüğüdür. Türkçe kaynak
  dildir: sıralama önce `tr`, sonra anahtar döner; eksik bir giriş ham anahtar yerine okunur
  Türkçe metin verir. Şablonlar `t('key')` çağırır, yönlendirici kendi oluşturduğu
  bildirim ve hatalar için `translate(key, locale)` kullanır. `app.js` çözülmüş katalogu
  `<script type="application/json" id="ui-strings">` ile alır.
- Ayrıntılı sözleşme ve gerekçeler: `docs/interface/ui-standard.md` §4a.

Seçili kaynak URL'de taşınır; böylece sayfa yenilendiğinde veya tablet üzerinde
paylaşıldığında kayıt/analiz bağlamı kaybolmaz. UI ve JSON API aynı kaynak
envanteri, izinli kök, göreli yol ve ortak enrollment/analysis yardımcılarını
kullanır; bu nedenle kaynak kaydı veya dosya değiştiğinde çalıştırma anında yeniden
çözümleme ve güvenlik kontrolü yapılır. UI iş sonuçları `JobStore` snapshot'ına
JSON-safe olarak yazılır; ham ses, embedding veya mutlak kaynak yolu snapshot'a
eklenmez. Tamamlanan, başarısız ve iptal edilen işler kalıcı terminal durumda
tutulur.

### Geçiş uyumluluğu

Eski adresler yeni yol tabanlı sayfalara 307 yönlendirir:

- `/ui/tools` → `/ui/analyze`
- `/ui/data` → `/ui/sources`
- `/ui/speakers` → `/ui/catalog`
- `/ui/library?tab=register` → `/ui/enroll`
- `/ui/library?tab=catalog` → `/ui/catalog`
- `/ui/library?tab=coherence` → `/ui/catalog#integrity`
- `/ui/workspace?tab=...` → ilgili yeni adres

`source` sorgu parametresi uygun yeni adreslere korunur. `/ui/settings`,
`/ui/architecture`, `/ui/dashboard` ve `/ui/benchmark-details` eski sunum
modüllerine değil, sırasıyla `/ui/admin/settings`, `/ui/admin/system`,
`/ui/workspace` ve `/ui/admin/benchmarks` adreslerine 307 yönlendirilir. Eski CSS/JS
adresleri de paketlenmiş `/ui/assets/app.css` ve `/ui/assets/app.js` adreslerine
yönlendirilir.

### Erişilebilirlik ve responsive davranış

Yeni kabuk semantik `nav`, `main`, `footer` ve `aria-live` bölgeleri
kullanır; marka, dil anahtarı ve tema düğmesi üst çubuk yerine sol paneldedir.
Sol panel her ekranı ayrı bir girişle listeler; doğrulama geçmişi
(`/ui/admin/benchmarks`) kendi girişine sahiptir ve o ekran kendi girişini
`aria-current="page"` ile işaretler.
Tüm form alanlarının etiketi vardır, hata mesajları `role=alert`, durum
mesajları `role=status` ile sunulur. Odak görünür, dokunma hedefleri en az 44px'dir,
mobil genişlikte yatay sayfa taşması yerine tek sütun düzeni uygulanır. HTMX
başarısız olduğunda standart form gönderimi ve tam sayfa gezinmesi çalışır.
Şu aşamada session-cookie web kimlik doğrulaması eklenmemiştir; JSON API için
mevcut bearer-token sözleşmesi korunur.

Birincil gezinme `nav.side-nav` landmark'ıdır ve etkin olan girdi
`aria-current="page"` ile işaretlenir. Bu işaret yalnızca panelin kendi
`<nav>`'ı içinde aranır: yönetim ekranlarının alt sekmeleri de `aria-current`
kullanır ve bu ayrı bir gezinme düzeyidir.

### Stil ve paketleme

Yeni sayfalar satır içi `<style>` veya Python'da üretilen HTML kullanmaz. Ortak
kabuk, responsive düzen ve durum stilleri `src/sa_app/ui/static/app.css`
içinde; küçük progressive enhancement davranışı `app.js` içindedir. Şablonlar
`src/sa_app/ui/templates/` altında paketlenir ve FastAPI uygulaması
`/ui/assets` yolunu statik olarak sunar. CDN kütüphaneleri yalnızca sunum katmanında
kullanılır; alan hesaplama veya dosya erişimi tarayıcıya bırakılmaz.

## Temel endpointler

| Method/path | Amaç |
|---|---|
| `GET /health` | Süreç canlı mı? Modeli yüklemek zorunda değildir. |
| `GET /ready` | Seçili model, DB, VAD/diarization dosyaları kullanılabilir mi? |
| `GET /v1/version` | Uygulama, algoritma sözleşmesi ve etkin backend sürüm/envanteri; `devices` alanında bileşen bazında çözümlenmiş cihaz (cpu/cuda) bilgisi. `resources` alanı tespit edilen `cpuBudget`, `memoryBudgetMb` ve `threadBudget` değerlerini raporlar. |
| `GET /v1/speakers` | Aktif konuşmacıları listeleme; `includeInactive=true` silinmişleri de döndürür. Her satır `models` alanında kişi başına `{modelKey, dimension, profileCount, referenceCount}` dökümünü içerir. Aktif referansların embedding çıkarma yapılandırması mevcut ayarlardan sapıyorsa satır `configMismatch=true` döner. |
| `GET /v1/speakers/config-status` | Güncel kritik embedding parametrelerini (`currentConfig`), parmak izini ve aktif ayarlardan sapan konuşmacı sayısı/listesini döndürür. |
| `GET /v1/speakers/{id}` | Tek konuşmacı: kimlik, model başına profiller, referanslar ve `settings` (`stored`, `current`, `currentFingerprint`, `mismatch` ve anahtar anahtar `diff`). Yalnız veritabanı okur; `includeInactive=true` pasif konuşmacıyı da döndürür, aksi hâlde 404. |
| `GET /v1/speakers/{id}/runs` | Konuşmacıya dokunan kayıt koşuları (yeni ek), her biri çözülmüş `settings`i ve konuşmacının o koşudaki sonucuyla; ayrıca `warnings` — koşunun atladığı kayıtlar ve gerekçeleri. İş kaydı kaybolduktan sonra da kalır. |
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
Benchmark koşumları (normal ve hazır doğrulama) ilerleme geri çağrısında checkpoint
aldığından denetlenebilir; tek dosyalık analiz işleri (`/v1/data-sources/{id}/process`
ve `run_inference` kullanan `/v1/embed`, `/v1/verify`, `/v1/identify` … uçları) iş
başlamadan önceki checkpoint'te duraklatılabilir/durdurulabilir — çalışmaya başlayan
tekil çıkarım tamamlanana kadar kesilmez. Böylece her ağır iş için Duraklat/Durdur
denetimi sunulur; hiçbir iş `controllable=false` ile başlamaz. Duraklatma sırasında iş
kaydı meşgul kalır; yeni ağır işler `409 JOB_BUSY` döner.
Anlık görüntüdeki `state` alanı `running|paused|cancelled` olur. İşlem sırasında
çalınabilir bir dosya biliniyorsa anlık görüntüde `currentAudioUrl` alanı da taşınır
(veri kaynağından toplu/tekil analiz işleri); iş kartı bu kayıt için bir dinleme
denetimi gösterir. Kayıt işinin saklı sonucundaki her `ENROLLED` satırı, enrolment
sırasında saklanan referans kayıtlarının adlarını `referenceAudio` listesinde taşır;
iş ayrıntı kartındaki sonuç tablosu her satır için aynı dinleme denetimini sunar.

Tüm sayfalarda sabit başlık içinde bir **iş şeridi** bulunur: `GET /v1/jobs/active`
yoklanır ve aşama etiketi (Dosyalar yükleniyor / Konuşmacı kaydediliyor / Sesler
analiz ediliyor), yüzde, geçen süre ve geçerli dosya gösterilir. Tam kontroller
(`/ui/jobs` içindeki Duraklat/Devam/Durdur düğmeleri) ayrıntılı iş kartında yer alır;
her iki görünüm de aynı `POST /v1/jobs/pause|resume|stop` uçlarını kullanır.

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
sürecinin ortamında zorlanır. Tespit mantığı `sa_app.resources` içindedir.

| `GET /v1/benchmarks/{id}` | Tek koşumun tam kaydını döndürür; detay sayfası bunu kullanır. |
| `DELETE /v1/benchmarks/{id}` | Koşum kaydını geçmiş klasörü altındaki `trash/` dizinine taşır (listelerden düşer). |
| `POST /v1/benchmarks/{id}/undelete` | Çöp kutusundaki koşum kaydını geri yükler. |
| `POST /v1/benchmarks/run` | Seçili veri setinde geçici metrik/eşik ayarlarıyla test çalıştırır; her manifest satırı tam bir kez koşulur (`testRuns`/`warmupRuns` artık yok sayılır). |
| `GET /v1/jobs/active` | Çalışan ağır işin (benchmark, batch enrollment, toplu/tekil analiz) canlı ilerleme anlık görüntüsü; boşta `{"active":false}`. `state` alanı `running\|paused\|cancelled`, `phase` alanı sayılan birimin ne olduğunu belirtir (`upload` = yüklenen dosya, `enroll` = kaydedilen konuşmacı, `analyze` = analiz edilen ses dosyası), `controllable` alanı ise işin checkpoint aldığını (yani duraklatma/durdurmanın gerçekten etkili olabileceğini) bildirir; işlenen kayıt çalınabilir olduğunda `currentAudioUrl` alanı da taşınır. |
| `POST /v1/jobs/pause` | Kontrol edilebilir (`controllable=true`) çalışan işi sonraki checkpoint'te bekletir; meşgul değilse, iş `running` değilse veya kontrol edilemiyorsa `409`. |
| `POST /v1/jobs/resume` | Kontrol edilebilir (`controllable=true`) duraklatılmış işi devam ettirir; meşgul değilse, iş `paused` değilse veya kontrol edilemiyorsa `409`. |
| `POST /v1/jobs/stop` | Kontrol edilebilir (`controllable=true`) işi sonraki checkpoint'te iptal eder (`409 JOB_CANCELLED` ile kapanır); meşgul değilse veya kontrol edilemiyorsa `409`. |
| `GET /v1/benchmark-datasets` | Kullanılabilir manifestleri ve yerleşik hızlı doğrulamayı listeler. |
| `GET/POST /v1/data-sources` | Yerel veri kaynağı envanterini listeler veya kaynak ekler (`speakerIdPattern` opsiyonel). Liste, ek olarak benzetilmiş (sentetik) `active-database` (SQLite kataloğu) ve `library-store` (`paths.enrollment` altındaki saklanan referans kayıtları; `sourceType=library`, `enabled` alanı `store_reference_audio` yansıtır) girdilerini içerir — arayüzler bunları listenin geri kalanı gibi tüketir. |
| `GET /v1/data-sources/preview-speakers` | Yol+desen için benzersiz konuşmacı ve atlanan klasör önizlemesi (kök korumalı). |
| `POST /v1/data-sources/select-path` | Sistem dosya penceresiyle yerel klasör/SQLite yolu seçer; `api.allow_local_file_dialog=true` (varsayılan) gerekir. |
| `GET /v1/data-sources/browse` | `api.allowed_data_roots` içindeki klasörleri ve dosyaları listeler; hiçbir girdi filtrelenmez (gizli dosyalar, sembolik bağlantılar ve her uzantı görünür), dizinler önce gelir. Uzak veya headless istemciler için ek ucu. |
| `PATCH/DELETE /v1/data-sources/{id}` | Kaynağı yeniler, etkinleştirir veya envanterden kaldırır. |
| `GET /v1/data-sources/{id}/inventory` | Kaynaktaki kişi, profil ve ses dosyalarını listeler. |
| `GET /v1/data-sources/{id}/analysis` | Klasör kaynağındaki kayıtların süre/boyut dağılımını (histogramlar, yüzdelikler) ve geçerli kayıt eşiklerine göre atlama/red/kırpma oranlarını döndürür. |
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

Yeni sayfalar yerel `<audio controls>` öğesini temel oynatıcı olarak kullanır.
`ui/static/app.js` isteğe bağlı olarak wavesurfer.js yükler; CDN veya tarayıcı
özelliği başarısız olsa da native ses denetimi ve sonuç tablosu çalışır. Yüklü
seslerin sonuç ekranında yeniden dinlenebilmesi için tekil işlem uçları
(`/v1/identify`, `/v1/verify`, `/v1/process`, `/v1/emotion`, `/v1/transcribe`,
`/v1/diarize`) yanıta `playbackToken` ekler; dosya `api.playback_ttl_seconds`
süresince `/v1/playback/{token}` üzerinden sunulur.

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

Bu üç işlem JSON API'de olduğu gibi gelişmiş ayarlar ekranında da üç düğme olarak
bulunur: `POST /ui/admin/settings/advanced` `<button name="action">` değerine göre
`validate` (yalnızca doğrular, çalışan servislere dokunmaz), `apply` (çalışma zamanına
uygular) veya `save` (uygular ve `.gui-local.json` dosyasına yazar) çalıştırır. Yazma
işlemini `config.loader.save_local_config` yapar; JSON API ve UI aynı atomik yazımı
paylaşır, böylece iki yol farklı dosya davranışı üretemez. Doğrulama her zaman önce
çalışır ve reddedilen bir form, operatörün yazdığı değerler korunarak yeniden çizilir;
hata metni suçlanan anahtarı adıyla belirtir (422). Alanlar `ApplicationConfig`
şemasından türetilir (`ui/advanced_settings.py`), etiketler de yapılandırma anahtarlarının
kendisidir; bölüm başlıkları ve düğmeler çevrilir.

`app.mode` bu ekranda **sunulmaz**, ancak şemada kalır. Hiçbir kod yolu onu okumaz:
çalışma alanı, kaynak, kayıt, analiz, işler ve katalog ekranları her zaman birlikte
sunulur, dolayısıyla bir mod açılır listesi hiçbir şeyi değiştirmeyen bir seçenek olurdu.
Anahtar `config/base.yaml`, `config/demo.yaml` ve kaydedilmiş `.gui-local.json`
dosyalarında bulunduğu ve `StrictModel` bilinmeyen anahtarları reddettiği için şemadan
da silinmez; form bu anahtarı görmediği için bir kaydetme işlemi mevcut değerini
korur.
Sadece iki YAML dosyası dağıtılır: `config/base.yaml` (tam şema) ve `config/application-docker.yaml`
(Docker için `SPEAKER_DATA_DIR`/`SPEAKER_MODEL_DIR` relocation). Eski profiller artık
`config/base.yaml` üzerine CLI `--set key=value` (veya `--key.subkey value` sugar) override setleri
olarak tanımlanır; detaylar `docs/architecture/configuration.md` ve `Makefile` hedeflerinde. `extends:
base.yaml` özel dosyalar için hâlâ desteklenir; iç içe mappingler deep-merge edilir,
liste/scalar değerler override ile tamamen değiştirilir.

`api.allowed_data_roots`, veri kaynağı olarak kaydedilebilecek güvenilir dosya sistemi
köklerini sınırlar; varsayılan yalnız `data/` dizinidir. Kaynak ekleme, envanter, enrollment
ve benchmark veri seti yolları bu köklerin dışına çıkamaz. `api.allow_local_file_dialog`
varsayılan açıktır; Kaynaklar ekranındaki "Klasörleri aç" bağlantısı yalnızca izinli
köklerde sunucu tarafı klasör/SQLite listesi gösterir. Uygulamayı güvenilmeyen bir
ağa açacaksanız bu anahtarı kapatın.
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
.\.venv\Scripts\python.exe -m uvicorn sa_app.api.app:app `
  --host 127.0.0.1 --port 8000
# benchmark one-liner örneği
.\.venv\Scripts\python.exe -m sa_app.cli.main --config config/base.yaml `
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

Bu aşamada tarayıcı için session-cookie authentication ve rol zorunluluğu
eklenmemiştir. `/v1/*` API ise `api.auth_required` açıkken mevcut bearer-token
sözleşmesini korur; varsayılan geliştirme/demo yapılandırması bunu kapalı tutar.
UI'yi internete açmadan önce ek olarak TLS, audit saklama/erişim politikası,
upload zararlı içerik kontrolleri ve biyometrik veri saklama politikası eklenmelidir.
