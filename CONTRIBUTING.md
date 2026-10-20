# SesAtlas gelistirme rehberi

## Branch akisi

- `main` kararlı branch'tir. Yalnızca pull request ve squash merge ile güncellenir.
- `dev` ortak entegrasyon branch'idir ve doğrudan push kabul eder.
- İsteğe bağlı çalışma branch'leri için `feature/`, `fix/` ve `hotfix/` önekleri kullanılır.
- `main` hedefli pull request herhangi bir branch'ten açılabilir.

`dev` üzerinde çalışmaya başlamadan önce güncel remote değişikliklerini alın:

```bash
git switch dev
git pull --rebase origin dev
```

Küçük, tek amaçlı ve açıklayıcı commitler oluşturun. Force push kullanmayın.

`main` üzerinde bir squash merge tamamlandıktan sonra release sorumlusu squash commit'ini `dev` geçmişine geri birleştirmelidir. Bu adım sonraki pull request'lerde aynı değişikliklerin çatışma olarak
yeniden görünmesini engeller:

```bash
git fetch origin main
git switch dev
git merge origin/main
git push origin dev
```

## GitHub credential kontrolü

Her klonlama işleminden sonra repodaki `pre-push` hook'unu bir kez etkinleştirin:

```bash
make hooks
```

`make install` bu adımı otomatik olarak da uygular; ayrıca tüm geliştirme bağımlılıklarını ve varsayılan CAM++ ile Emotion2Vec+ Base modellerini hazırlar. Yalnız bağımlılık gereken hafif bir
geliştirme ortamı için `make install MODELS=none`, yalnız model hazırlamak için `make install-models MODELS=default` kullanılabilir. Hook, HTTPS ile GitHub'a yapılan her push öncesinde Git credential
helper içinde kullanıcı ve token bulunduğunu kontrol eder. Secret değerini loglamaz; credential eksikse push'u durdurur. SSH ve GitHub dışı remote'lar kendi kimlik doğrulama mekanizmalarını kullanmaya
devam eder.

## Commit öncesi sürüm kontrolü

`make hooks` ayrıca `pre-commit` hook'unu kurar. Commit atıldığında hook, sahnelenen (staged) ağacın iki sürüm dosyasında (`pyproject.toml`, `src/sa_app/__init__.py`) eşitlenmiş ve HEAD'deki sürümden
büyük bir sürüm taşıdığını doğrular (`scripts/bump_version.py check --staged`). Sürüm bumplamayı unutan ya da kullanılmış bir sürümü yineleyen commit'ler yerel olarak reddedilir. Merge commit'leri
otomatik atlanır; amend, `fixup!` ve revert gibi bir sürümü meşru olarak yeniden kullanan commit'ler için `git commit --no-verify` kullanın.

## Yerel kalite kontrolü

Geliştirme bağımlılıklarını ve varsayılan modelleri kurup push öncesinde kalite kapısını çalıştırın. Komutlar proje yorumlayıcısını kullanır: `make` hedefleri `.venv` sanal ortamını (yoksa `PATH`
üzerindeki `python3`/`python`) otomatik seçer; `make` olmadan yazılan ham komutlarda bu yorumlayıcıyı çağırın (POSIX: `.venv/bin/python`, Windows: `.venv\Scripts\python`).

```bash
make install
make quality
make coverage
```

`make coverage` yalnız deterministik testleri çalıştırır (birim testleri ve `TEST_TARGETS` içindeki API/işlem hattı/benchmark/faiss-parity entegrasyon dosyaları; modelleri gerçek dosyalardan
yüklemeyen stub ve `demo_config` fikstürleri kullanır, `test_faiss_parity.py` faiss kurulu değilse `importorskip` ile atlanır); terminalde eksik satırları gösterir, makine tüketimi için `coverage.xml`
ve `coverage.json`, tarayıcıda inceleme için `htmlcov/index.html` oluşturur ve sonunda paket paket özet tablosu basar. Özet tablosu terminalde renklidir: satır yüzdesi %90+ yeşil, %60–90 turuncu, %60
altı kırmızı basılır (`NO_COLOR=1` ile kapatılır). HTML raporundaki renkler aynı eşiklerle `scripts/theme_htmlcov.py` tarafından uygulanır: dosya sayfalarında satır kırmızı/yeşil/turuncu olur, index
tablolarında her modül satırının Total sütunundaki değere göre tüm satır yeşil (>=%90), turuncu (%60-90) veya kırmızı (<%60) arka plana boyanır. Branch kapsamı lardan eklenir ve branch-aware toplamın
`72%` altına düşmesi kapıyı kırar (bkz. `[tool.coverage]` pyproject.toml içinde). Bu çalışma çıktıları Git tarafından izlenmez.

Windows üzerinde `make` yoksa eşdeğer komutlar projenin sanal ortam yorumlayıcısıyla şunlardır:

```powershell
.venv\Scripts\python -m pytest tests/unit
.venv\Scripts\python -m ruff check .
.venv\Scripts\python -m ruff format --check .
.venv\Scripts\python -m mypy
.venv\Scripts\python -m pytest tests/unit --cov=sa_app --cov=sa_core --cov=sa_emotion --cov=sa_speaker --cov=sa_stt --cov=sa_tts --cov-report=term-missing --cov-report=xml --cov-report=html --cov-report=json
.venv\Scripts\python scripts/coverage_summary.py coverage.json
```

Unit testler ağ erişimi, gerçek model ağırlığı veya kalıcı kullanıcı verisi gerektirmemelidir. Gerçek model ve bileşenler arası senaryolar `tests/integration` altında tutulur.

## Pre-commit kontrol listesi

Her commit'ten önce aşağıdaki kontrolleri uygulayın:

- [ ] Re-read `git status --short`; only intended files are staged.
- [ ] `make test-unit` passes.
- [ ] `make lint` passes.
- [ ] `make format` passes (run `ruff format .` to fix).
- [ ] `make type-check` passes.
- [ ] Relevant integration tests pass when optional runtimes/models are available.
- [ ] New behavior and bug fixes have deterministic tests.
- [ ] Optional dependencies remain lazy and produce actionable selection-time errors.
- [ ] No secrets, recordings, transcripts, databases, indexes, model weights, debug prints,
  generated coverage output, or other runtime artifacts are staged.
- [ ] Configuration/API/CLI/artifact behavior changes are documented.
- [ ] `make version-check` confirms project/package versions match and Semantic
  Versioning is appropriate.
- [ ] The completed item is removed from `docs/plans/TODO.md`.
- [ ] Commit type is one of `fix`, `feat`, `release`, `docs`, `test`, `maint`; subject contains
  `sesatlas <version>` and the commit has a short explanatory body.
- [ ] No force-push is used.

## Versiyonlama

SesAtlas sürümleri `MAJOR.MINOR.PATCH` biçiminde Semantic Versioning kullanır ve henüz **yayınlanmamıştır**: aktif geliştirme boyunca `MAJOR` `0` kalır.

- `MAJOR`: Yalnızca sahibin açık onayıyla (`SESATLAS_APPROVE_MAJOR=1`) `1.0.0` yayınında artar.
- `MINOR`: Yeni özellik ve `0.x` geliştirme dönemindeki geriye uyumsuz değişiklikler.
- `PATCH`: Geriye uyumlu hata, güvenlik veya dokümantasyon düzeltmesi.

`main` hedefli her pull request sürümü artırmalıdır. Sürüm dosyalarını elle değiştirmeyin; aşağıdaki komut `pyproject.toml` ile paket `__version__` değerini birlikte günceller ve açıklama gövdeli,
doğrulanmış türde bir commit oluşturur:

```bash
make version-bump BUMP=minor TYPE=feat \
  DESCRIPTION="add batch transcription" \
  DETAILS="Allow queued Turkish transcription runs with persisted artifacts."
```

Seviye/tür eşleşmesi zorunludur: `major/release`, `minor/feat` ve patch için `fix|docs|test|maint`. `major/release` adımı ayrıca `SESATLAS_APPROVE_MAJOR=1` ortam değişkenini gerektirir. Birden fazla
geliştirme commit'i tek bir release pull request'inde birleşiyorsa en yüksek gerekli seviye bir kez uygulanır.

## Pull request ve merge

`main` hedefli pull request için:

1. Unit test, Ruff ve mypy kontrollerinin tamamı geçmelidir.
2. En az bir ekip üyesi onay vermelidir.
3. Açık review konuşmaları çözülmelidir.
4. Branch, güncel `main` ile uyumlu olmalıdır.
5. Merge işlemi squash yöntemiyle yapılmalıdır.
6. `pyproject.toml` sürümü `main` üzerindeki sürümden büyük olmalıdır.

Yeni bir commit gönderildiğinde önceki onay geçersiz sayılır ve tekrar inceleme gerekir.

## Dokümantasyon düzeni

- Canlı görev listesi `docs/plans/TODO.md` dosyasıdır; tamamlanan işler her commit'ten
  önce bu listeden çıkarılır.
- Açık teknik borç ve bilinen sınırların bağlamı `docs/operations/known-limitations.md`'de toplanır.
- `docs/` beş kümeye ayrılır ve `docs/README.md` dizin görevi görür:
  `architecture/` (mimari, işlem hattı, yapılandırma), `engines/` (motor başına referans),
  `interface/` (REST API, web arayüzü, arayüz standardı), `operations/` (benchmark, artefaktlar,
  bilinen sınırlar, dersler) ve `plans/` (henüz uygulanmamış işler).
  `docs/design/` / `docs/reviews/` gibi ayrı not klasörleri tutulmaz; değerli kararlar ilgili
  modül dokümanına taşınır, eski içerik git geçmişinde kalır.
