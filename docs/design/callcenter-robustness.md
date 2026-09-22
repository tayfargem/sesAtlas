# Çağrı Merkezi Sağlamlaştırma Tasarım Notu

## Problem

Gerçek çağrı merkezi stereo kayıtlarında üç temel sorun gözlenir:

1. **Kanal karışması / yönlendirme değişimi:** Transfer sonrası sol/sağ kanalların
   hangi tarafa (müşteri / çağrı merkezi) ait olduğu değişebilir. `channel_mode: split_channels`
   veya otomatik ayrım bu durumda güvenilmezdir.
2. **Kanaldan çok konuşmacı:** Her kanaldaki ses tek kişi değildir (ör. robot + canlı
   operatör aynı kanalda). Kanal bazlı kimlik/kayıt yanlış kişilere atıf yapar.
3. **Etiketli veri yok:** Robot/operatör ayrımı önceden bilinmez; mevcut GSM analiz
   akışları (CROSSTALK eşiği, oylama) karar metnine uygun değil.

## Karar

- **Faz 1 (robot eleme):** Robot çağrı başında konuştuğu için kaydın **SON** `analysis_window_seconds`
  penceresini işlemek yeterlidir. Kuyruk penceresi `analysis_window_origin: tail` ile tipik
  değer 120 saniyedir (tunable: `analysis_window_seconds`).
- **Faz 2 (tek akış + diyarlama):** Kanal ayrımını terk et, stereo'yu `mono`'ya indir ve
  kaydı **tek akış** olarak ele al; konuşmacılar diyarlama tarafından ayrıştırılsın.
  Mono birleştirme **pencere bazlı enerji seçimi** (`mono_merge: energy_select`) ile yapılır:
  her `merge_window_seconds` penceresinde RMS enerjisi daha yüksek kanal seçilir.
  Böylece bir kanal sessiz/kesintili olsa bile çapraz konuşma büyük ölçüde korunur
  (basit ortalama sinyali söndürür).
- **A0 (ön eleme):** Geçersiz kısa kayıtlar model alımını boşa harcamasın diye parametrik
  skip kuralları: `min_file_duration_seconds` (60 sn) **veya** `min_file_size_bytes` (3 MB)
  altındaki dosyalar `skip_policy`'e göre atlanır (varsayılan `skip`) veya hata sayılır (`error`).
  İki eşik OR'dur: süre önce, geçerse boyut kontrol edilir.
- **Tercih edilen akış:** `channel_mode: mono`, `prefer_channel_separation: false`,
  `mono_merge: energy_select`, `analysis_window_origin: tail`, diyarlama açık
  (`min_speakers: 2`, `max_speakers: 6`). Bu kombinasyon `config/application-callcenter.yaml`
  profilinde toplanır. Kanal ayrımı isteğe bağlı sayaç/analiz için ayrı kalır; karar metni
  yerine geçmez.

## Uygulama (bu değişiklikler)

- `AudioConfig`'e `analysis_window_origin` (full/head/tail), `analysis_window_seconds`,
  `mono_merge` (mean/energy_select), `merge_window_seconds`, `min_file_duration_seconds`,
  `min_file_size_bytes`, `skip_policy` (skip/error) alanları. Model varsayılanları muhafazakâr:
  penceresiz (full/0), mean merge, kapalı eşikler. Operasyonel 60 sn / 3 MB / skip default'ları
  `base.yaml`'e konur (repo kuralı: model 25 sn vs base 300 sn).
- `AudioPreprocessor.preprocess`: gate (TOO_SHORT / SMALL_FILE), süre politikası sonrası ama
  resample öncesi analiz penceresi crop'u. `streams`: mono dalında `energy_select` merge.
  Bu kurallar `scope="enrollment"` kapsamında çalışır; benchmark, tek dosya inference ve duygu
  analizi `scope="inference"` ile bu kuralları atlar ve dosyanın tamamını işler.
- `AudioSkippedError(SpeakerRecognitionError)` (code attr). `skip_policy: error` → `InvalidAudioError`.
  API: `AudioSkippedError` → 422, `{error: "SKIPPED", code, detail}`.
- GSM analiz (`_analyze_recording`): `AudioSkippedError` → rapor durumu `exc.code`
  (TOO_SHORT / SMALL_FILE); `GsmPhoneReport.skipped_count` ve `gsm_inventory` uyarı detayı.
- Kayıt (`EnrollmentService`): kurallara takılan ya da konuşmadığı için embed edilemeyen
  dosyalar `EnrollmentResult.warnings` içine uyarı olarak eklenir, loglanır ve atlanır;
  geri kalan kayıtlar işlenmeye devam eder. Tümü atlanırsa "kullanılabilir ses yok" hatası;
  aksi halde toplam-konuşma eşiği kontrolü her zamanki gibi uygulanır.
- `extract_extraction_config`: embedding'i etkileyen `mono_merge` / `analysis_window_*`
  yalnız varsayılandan farklıysa fingerprint'e eklenir (eski profillere yanlış uyarı yok).
- `application-callcenter.yaml` profili: tail 180 sn, energy_select, mono, diyarlama 2–6 kişi.

## Takip (bu commit'te değil)

- Robot/IVR seslerinin ön bilgi olarak kaydı (rezerve profil + `ROBOT` etiketiyle).
- `analysis_window_seconds` değerinin gerçek kayıtlarla doğrulanması (başlangıç önerisi 120–180 sn).
- Transfer/sayıcı tespiti için ayrı ses analiz modülü.

## Doğrulama

- `.venv\Scripts\python -m pytest tests/unit`
- `.venv\Scripts\python -m ruff check .`
- `.venv\Scripts\python -m mypy`