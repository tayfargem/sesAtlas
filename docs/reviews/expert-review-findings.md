# Uzman genel incelemesi ve iyileştirme önerileri

Tarih: 2026-08-23
Kapsam: Sürüm 0.5.1 anlık görüntüsü; dosya yapısı, iş akışı, implementasyon, sistem mimarisi,
GUI, dokümantasyon, test, raporlama, güvenlik ve SOLID uygunluğu. Bulgular güncel kod üzerinde
tek tek doğrulanmıştır (138 unit test, ruff ve mypy geçer durumdadır).

## Yönetici özeti

| Alan | Not | Özet |
|---|---|---|
| Sistem mimarisi | A− | Temiz katmanlı yapı; abstract base + factory deseni tutarlı |
| Implementasyon kalitesi | B+ | Lazy import disiplini örnek nitelikte; birkaç kırılgan hack var |
| Test | B+ | Unit testler kaliteli ama API katmanı kalite kapılarında hiç koşmuyor |
| GUI | C+ | Minifiye tek satır HTML Python string'lerinde; bakımı çok zor |
| Güvenlik | D | Auth/CORS/rate limit yok; sunucu tarafında tkinter diyalog açılıyor |
| Dokümantasyon | A− | Olağanüstü detaylı; iki çelişkili ifade dışında güncel |
| Repo hijyeni / süreç | B− | Commit konvansiyonu %76 ihlal; çöp dosyalar ve yetim artifact |
| Paketleme | C | Çalışan ancak hileli `force-include` çözümü gerçek DX sorunu doğuruyor |

## Bulgular ve düzeltme önerileri

### B1 — KRİTİK: `force-include` paketlemesi editable install değil

`pyproject.toml` içinde `[tool.hatch.build.targets.wheel.force-include]` ile `"src" =
"speaker_recognition"` eşlemesi kullanılıyor. Doğrulama: `.venv/Lib/site-packages/
speaker_recognition/__init__.py` zaman damgası kurulum anına aittir, site-packages altında
`.pth` dosyası yoktur. pip "editable" dese bile dosyalar fiziksel kopyalanır.

Sonuç: `pip install -e .` sonrası `src/` içinde yapılan her düzenleme yeniden kurulum
yapılmadan sessizce etkisiz kalır. Bu, CI'da görünmeyen, lokalde yanlış kod çalıştıran sinsi
bir regression kaynağıdır. Ayrıca düz `src/` yerleşimi `api`, `audio`, `config`, `utils` gibi
jenerik adları üst seviye modül yapma riski taşır.

Öneri: Kodu standart `src/speaker_recognition/` altına geri taşıyın ve pyproject'te
`packages = ["src/speaker_recognition"]` kullanın. Tüm import'lar zaten `speaker_recognition.*`
biçiminde olduğundan hiçbir modül kodu değişmez; yalnızca dizin taşıması gerekir.

### B2 — Ortam hatası: pytest temp klasörünün ACL'si bozulmuş

`%TEMP%\pytest-of-topas` dizininin izinleri bozulmuştur (takeown/icacls/rd bile erişim
reddediyor). Lokal koşularda 87 passed / 51 error görülür; sebep kod değil ortamdır.
Hata `_pytest/tmpdir.py` içindeki `PermissionError: [WinError 5]` olarak görünür.

Öneri: Yönetici PowerShell ile dizini silin veya kalıcı çözüm olarak pyproject'e ekleyin:
`addopts = "-ra --basetemp=.pytest-tmp"` ve `.gitignore` girdisi. ACL'nin neden bozulduğu
(farklı kullanıcı ya da elevated process) ayrıca araştırılmalıdır.

### B3 — MAJOR: Kalite kapıları API katmanını hiç çalıştırmıyor

CI yalnızca `tests/unit` koşturur; oysa REST yüzeyini ve WebSocket akışını test eden
deterministik dosyalar (`test_api.py`, `test_pipeline.py`, `test_benchmark.py`,
`test_faiss_parity.py`) `tests/integration/` altındadır ve altı integration dosyasından
yalnızca ikisi `@pytest.mark.integration` taşır. Böylece `app.py` (1242 satır) hiçbir gate'e
takılmadan bozulabilir.

Öneri: Deterministik dört dosya `tests/unit/` altına taşınmalı (veya integration conftest'iyle
otomatik etiketlenmeli); gerçek model ağırlığı gerektiren iki dosya marker ile kalmalıdır.

### B4 — MAJOR: Duck-typing hack'i pipeline'da

`pipeline/speaker_pipeline.py:162-171`: identifier imzası `except TypeError` + `"positional
argument" in str(exc)` string kontrolüyle yakalanıyor. Gerçek TypeError'lar da yutulur;
kırılgandır.

Öneri: İmza uyumu startup'ta `inspect.signature` ile çözülmeli ya da eski imza kaldırılmalıdır
(0.x sürümünde breaking kabul edilebilir).

### B5 — MAJOR: `/ready` özel üyelere ulaşıyor

`api/app.py:917` ve `app.py:933`: `runtime.pipeline.vad._load()` ve
`runtime.emotion.analyzer._load()` çağrıları kapsülleme ihlalidir; refactor'ta sessizce kırılır.

Öneri: Base arayüzlere varsayılan no-op `warm_up() -> None` metodu eklenip `/ready` bunu
çağırmalıdır.

### B6 — MAJOR: Güvenlik katmanı yok

- Auth, CORS ve rate limit hiçbir yerde yoktur. Dockerfile `0.0.0.0` adresine bağlanır;
  ağdaki her istemci konuşmacı silebilir (`DELETE /v1/speakers/{id}`) ve keyfi CSV manifest
  yolu okuyabilir.
- `POST /v1/data-sources/select-path`, sunucu sürecinde tkinter yerel dosya diyaloğu açar
  (`api/local_path_picker.py:19`). Masaüstü-kiosk senaryosu için tasarlanmış olsa da HTTP
  üzerinden tetiklenebilir olması hem güvenlik hem mantık hatasıdır (headless ortamda patlar).
- `data_sources.py` keyfi dosya sistemi yollarını kayıt edip envanter dökebilir; bilgi
  sızıntısı yüzeyidir.

Öneri (asgari): Yapılandırmaya `api.auth_token` ekleyip middleware'de `Authorization: Bearer`
zorunlu kılının (lokalde opsiyonel). `select-path` ucunu `allow_local_file_dialog: bool = false`
bayrağıyla kapatabilir hale getirin. Veri kaynağı köklerini beyaz listeyle sınırlayın.

### B7 — Doküman çelişkileri

- `docs/architecture.md:86`: "Transcription yapılmaz" ifadesi 0.4.0'da eklenen STT modülüyle
  çelişir. `README.md:384` kapsam dışı listesinde de transcription sayılırken README başka
  bölümde `/v1/transcribe` uç noktasını belgeliyor.
- `.github/pull_request_template.md`: `python -m mypy src` öneriyor; gerçeği `python -m mypy`
  (pyproject `packages=["speaker_recognition"]` hedefler).

### B8 — Süreç ve depo hijyeni

- 46 commit'in 35'i AGENTS.md commit biçimine uymuyor; son on commit uyumlu.
  Konvansiyonun hook ile zorlanması gerekir (insan hafızasına bırakılmamalı).
- `reports/coverage/*.json|.md` git'te izleniyor; PRECOMMIT_CHECKLIST bunu yasaklıyor.
  `git rm --cached reports/coverage/*` yapılmalı.
- `mermaid-diagram.svg` hiçbir dosyada referans verilmiyor ve içeriği eskimiş durumda; silinmeli
  veya tüketici belgelenmelidir.
- Diskte `src/speaker_recognition/__pycache__` altında 100+ ölü `.pyc` duruyor.
  `scripts/clean_pycache.sh` bash-only olduğu Windows makinede kullanışsız ve hiçbir akışa bağlı
  değil; silinmeli veya PowerShell karşılığı yazılmalıdır.

### B9 — Küçük kod kokuları

- `api/app.py`: `create_app` içinde yaklaşık 30 closure route; ServiceState, serileştirme,
  benchmark orkestrasyonu ve WS protokolü tek dosyada. Router'lara bölünmeli.
- `tests/conftest.py`: config CWD'ye göre yükleniyor; repo dışından pytest çalıştırılırsa tüm
  fixture'lar kırılır. `Path(__file__)` tabanlı çözülmeli.
- `scripts/download_models.py`: hash hesabına `models/**/repository/**/__pycache__/*.pyc` dahil
  oluyor (yalnız `.cache` filtreleniyor); manifest doğrulaması sahte negatif verebilir.
- `scripts/make_telephone_variant.py`: `audioop` kullanıyor (Python 3.13'te kaldırıldı);
  mevcut `<3.13` kısıtı var fakat zaman bombası niteliğinde.
- Sağlayıcı listeleri üç yerde kopya: `install_project.MODEL_NAMES`, `download_models` argparse
  seçenekleri ve `DEFAULT_REVISIONS`; sürüklenme yalnızca varsayılan grup için testle yakalanıyor.

## SOLID uygunluk değerlendirmesi

| Prensip | Durum | Kanıt |
|---|---|---|
| SRP | Kısmen | Domain/servis katmanları iyi ayrışmış; ancak `app.py` tek dosyada 40 route +
ServiceState + serileştirme + benchmark orkestrasyonu + WS protokolü barındırıyor. |
| OCP | İyi | Yeni embedder/VAD/diarizer/STT sağlayıcısı eklemek yeni adaptör + factory satırı;
mevcut kod değişmiyor. Metrik profilleri uzatmaya açık. |
| LSP | İyi | `SpeakerEmbedder`, `SpeakerSearchBackend`, `VoiceActivityDetector` sözleşmeleri
fake'lerle tutarlı; `tests/integration/test_faiss_parity.py` bunun kanıtı. |
| ISP | İyi | Base arayüzler dar: tek metot + metadata. Emotion/STT isteğe bağlı ayrık servisler. |
| DIP | Çoğunlukla | Pipeline/factory somut sınıflara değil abstract'lara bağlı; config enjekte
ediliyor. İstisna: veri kaynağı içe aktarmada doğrudan `sqlite3.connect` (repository soyutlaması
bypass), `/ready` özel üye erişimi (B5). |

Genel SOLID skoru PoC ölçeğine göre yüksektir; ana teknik borç presentation katmanındadır.

## Sıfırdan kurulacak olsaydı plan

Faz 0 — İskelet:

```
src/atlas/
  domain/        # saf dataclass'lar; IO import'u yok
  ports/         # Embedder, Vad, Diarizer, Stt, Search, Repository (Protocol)
  adapters/{embedding,vad,stt}/
  services/      # EnrollmentService, IdentificationService
  api/           # FastAPI router'ları (routes/*.py, her domain ayrı)
  ui/            # templates/*.html ayrı dosyalar; Python string'i değil
tests/{unit,integration}/
```

Kritik kararlar:

1. Standart `src/paket/` yerleşimi ilk günden (B1 yaşanmaz).
2. Port/Adapter deseni ve lazy-import kuralı dokümante değil CI'da zorunlu (import-time ağır
   bağımlılık taraması yapan lint testi).
3. GUI varlıkları Python string'i değil `templates/` altında ayrı dosyalar; paylaşılan `esc()`,
   nav ve fetch sarmalayıcısı tek `app.js`'te. Beş sayfa arasındaki JS tekrarını bitirmek için
   buildsiz bir yaklaşım (Alpine.js/htmx) değerlendirilir.
4. Güvenlik varsayılanı: token auth + `127.0.0.1` bind; Docker'da opt-in açılır.
5. CI ilk commit'te: unit + ruff + mypy + coverage eşiği (%80) + deterministik API testleri unit
   kademede.
6. Konvansiyon otomasyonu: `{type}(sesatlas {sürüm})` formatı commit hook'uyla anında zorlanır.

Faz 1 — Dikey dilim: fake embedder + numpy search + enroll/identify + üç endpoint + tek HTML
sayfası, uçtan uca testli.

Faz 2 — Gerçek backend'ler: campplus, faiss, VAD, diarization; her biri adaptör + parity testi.

Faz 3 — Benchmark/kalibrasyon: manifest formatı, EER/threshold kalibrasyonu, koşu geçmişi
deposu (mevcut tasarım bu fazda örnek alınmaya değer).

Faz 4 — STT, emotion ve WebSocket canlı akış.

Mevcut projede faz sıralaması ve mimari kararlar büyük ölçüde doğru atılmıştır. Sıfırdan
kurulumdaki başlıca farklar: standart yerleşim, güvenliği ilk günden katmanlaştırmak, UI
varlıklarını koddan ayırmak ve süreci otomatik zorlamaktır.

## Öncelik sırasıyla aksiyon listesi

1. 🔴 `src/` içerikğini `src/speaker_recognition/` altına geri taşı (B1) + yeniden kurulum.
2. 🔴 pytest basetemp çözümü ve bozuk `%TEMP%\pytest-of-topas` temizliği (B2).
3. 🟠 Deterministik integration testlerini unit kademeye taşı (B3).
4. 🟠 Bearer auth opsiyonu + `select-path` guard + Docker host sertleştirme (B6).
5. 🟡 `architecture.md:86` ve `README.md:384` transcription çelişkisini gider (B7).
6. 🟡 `_load` yerine `warm_up()` port metodu; TypeError hack'ini kaldır (B4, B5).
7. 🟢 Coverage raporlarını untrack, svg/pyc temizliği, commit hook otomasyonu (B8).

## Uygulama durumu

Bu bölüm 2026-08-23 tarihinde inceleme metni silinmeden eklenmiştir. “Yaptım” ifadesi,
değişikliğin kod/config/test veya süreç otomasyonu olarak uygulandığını ve yerel kalite
kontrollerinden geçtiğini belirtir.

### B1 — Yaptım

Kaynak kodu standart `src/speaker_recognition/` düzenine geri taşıdım ve Hatch hedefini
`packages = ["src/speaker_recognition"]` yaptım. Logo da gerçek paket varlığına taşındı.
Editable kurulumu yeniledim; `speaker_recognition.__file__` artık çalışma ağacındaki
`src/speaker_recognition/__init__.py` dosyasını gösteriyor.

### B2 — Yaptım / ortam temizliğini yapmadım

`--basetemp=.pytest-tmp` ayarını ve `.gitignore` girdisini ekledim; testler artık bozuk kullanıcı
TEMP ACL'sine bağlı değil. `%TEMP%\pytest-of-topas` klasörünü silmedim: depo dışındaki bu dizin
yönetici sahipliği/ACL onarımı gerektiriyor ve proje düzeltmesinin parçası olarak ayrıcalıklı,
geri döndürülemez bir sistem temizliği yapmak doğru değil.

### B3 — Yaptım

Dört deterministik dosyayı fiziksel olarak taşımak yerine unit kalite komutuna açıkça ekledim:
`test_api.py`, `test_pipeline.py`, `test_benchmark.py` ve `test_faiss_parity.py`. Böylece dosya
sınıflandırması korunurken Python 3.11/3.12 CI matrisi ve `make test` aynı kapsamı zorunlu kılıyor;
gerçek model testleri marker'lı integration kademesinde kalıyor.

### B4 — Yaptım

Pipeline ve identifier içindeki iki `except TypeError` imza fallback'ini kaldırdım. Fake/test
uygulamalarını mevcut `metric=None` sözleşmesine uydurdum; gerçek `TypeError` artık yutulmuyor.

### B5 — Yaptım

VAD, diarizer ve emotion taban arayüzlerine herkese açık, varsayılan no-op `warm_up()` ekledim.
Gerçek adaptörler bunu uyguluyor ve `/ready` yalnız bu public sözleşmeyi çağırıyor.

### B6 — Kısmen yaptım

- **Yaptım:** `api.allow_local_file_dialog=false` güvenli varsayılanını ekledim; kapalıyken endpoint
  `403` döndürüyor.
- **Yaptım:** `api.allowed_data_roots` beyaz listesini ekledim; ekleme, güncelleme, envanter,
  enrollment, işleme ve benchmark CSV yolları bu sınırın dışına çıkamıyor. Bu iki dosya sistemi
  güvenlik ayarı çalışan API üzerinden genişletilemiyor; değişiklik process restart gerektiriyor.
  (Sonraki revizyon: beyaz liste işlem sınırı olarak korundu; yönetimi ise diğer ayarlar gibi
  Ayarlar ekranından anında yapılabilir. Ürün kararıyla `allow_local_file_dialog` masaüstü
  kullanım kolaylığı için varsayılan açık geldi; güvenilmeyen ağa açılan kurulumlarda kapatılmalı.)
  Varsayılan kök yalnız `data/`.
- **Yapmadım:** Uygulama içine bearer auth eklemedim. Mevcut web UI ve browser WebSocket akışı
  güvenli bir token oturumu/yenileme mekanizmasına sahip değil; yalnız HTTP middleware eklemek UI'ı
  kırarken query-string token kullanmak token'ı loglara ve geçmişe sızdırır. Bu PoC doğrudan güvenilmeyen
  ağa açılmamalı; authentication ve rate limiting reverse proxy/private network sınırında uygulanmalı.
- **Yapmadım:** CORS middleware eklemedim. Middleware olmaması cross-origin erişimi açmaz; tarayıcının
  same-origin politikası mevcut durumda daha kısıtlayıcı güvenli varsayılandır.
- **Yapmadım:** Docker içindeki bind adresini `127.0.0.1` yapmadım. Container içinde loopback'e bind
  etmek yayınlanan portu erişilemez kılar; dış erişim zaten `docker run -p`/orchestrator ile açıkça
  seçilir. README'ye doğrudan güvenilmeyen ağa açmama ve reverse proxy sınırı şartını ekledim.

### B7 — Yaptım

STT'nin mevcut fakat varsayılan kapalı olduğunu architecture ve README'de tutarlı hale getirdim.
PR şablonundaki mypy komutunu `python -m mypy`, test komutunu deterministik gate'i kapsayan
`make test` olarak düzelttim.

### B8 — Kısmen yaptım

- **Yaptım:** Commit mesajı doğrulayıcısı, `commit-msg` hook'u ve unit testlerini ekledim.
- **Yaptım:** Üretilmiş dört coverage raporunu Git takibinden çıkardım; yerel kopyalar `.gitignore`
  nedeniyle korunuyor.
- **Yaptım:** Ölü `__pycache__` dizinlerini temizledim ve Windows için sınır kontrollü
  `scripts/clean_pycache.ps1` ekledim.
- **Yapmadım:** `mermaid-diagram.svg` dosyasını silmedim. Dosyanın sahibi/tüketicisi belirsiz ve bu
  çalışma için silinmesi işlevsel ya da güvenlik faydası sağlamıyor; kullanıcı varlığını geri
  döndürülemez biçimde kaldırmak yerine ayrı bir içerik sahipliği kararı olarak bıraktım.
- **Yapmadım:** Geçmişteki 35 commit'i yeniden yazmadım. Bu, paylaşılan branch tarihini bozacak
  force-push gerektirir; hook bundan sonraki yerel commit'lerde kuralı uygular.

### B9 — Kısmen yaptım

- **Yaptım:** `tests/conftest.py` config yolunu `Path(__file__)` tabanlı mutlak kökten çözüyor.
- **Yaptım:** Model manifest hash hesabı `.cache`, `__pycache__`, `.pyc` ve `.pyo` artefaktlarını
  dışlıyor; regression testi eklendi.
- **Yapmadım:** `api/app.py` router ayrıştırmasını bu düzeltme setine katmadım. Bu, yaklaşık 30 route'un
  taşındığı geniş ve yüksek çakışmalı bir mimari refactor; davranış düzeltmesi değil ve artık CI'a
  alınan API testleri korumasında ayrı, küçük commit'lere bölünmeli.
- **Yapmadım:** `audioop` değişimini yapmadım. Projenin resmi Python sözleşmesi `<3.13`; bit düzeyinde
  G.711 parity fixture'ları olmadan codec implementasyonunu değiştirmek mevcut veri üretimini sessizce
  bozma riski taşır. Python 3.13 desteği planlandığında referans vektörlerle birlikte ele alınmalı.
- **Yapmadım:** Üç sağlayıcı listesini bu sette birleştirmedim. Bunlar kurulum/indirme scriptlerinin
  farklı kabul kümelerini temsil ediyor ve mevcut testler varsayılan grubun sürüklenmesini yakalıyor;
  ortak katalog refactor'u ayrı davranış sözleşmesi ve script CLI testleriyle yapılmalı.
