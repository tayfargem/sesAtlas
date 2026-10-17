"""Server-side presentation catalogue for the operator UI.

Localisation is presentation-only and deliberately narrow:

- Only operator-facing chrome is translated. API routes, payload fields,
  configuration keys, job states and code identifiers stay English, because they
  are read by scripts, logs and API clients rather than by people.
- Translation happens on the server. The templates are the single source of truth
  for every page, so swapping strings in the browser would contradict the UI
  standard (rule 6) and would leave the page half-translated without JavaScript.
- The choice is a cookie, set by a plain link, so switching works with
  JavaScript disabled (rules 1 and 2).

Turkish is the source language: every entry carries a ``tr`` value, and lookup
falls back to it, then to the key itself. A missing entry therefore renders the
Turkish text rather than a raw key or an exception.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

DEFAULT_LOCALE = "tr"
LOCALES = ("tr", "en")
LOCALE_COOKIE = "sesatlas-lang"
#: Short, self-describing names shown in the switch itself.
LOCALE_LABELS: Mapping[str, str] = {"tr": "TR", "en": "EN"}

# fmt: off
CATALOG: dict[str, dict[str, str]] = {
    # --- shell -------------------------------------------------------------
    "html_lang": {"tr": "tr", "en": "en"},
    "shell.skip": {"tr": "İçeriğe geç", "en": "Skip to content"},
    "shell.brand_label": {"tr": "SesAtlas çalışma alanı", "en": "SesAtlas workspace"},
    "shell.nav_label": {"tr": "Ana gezinme", "en": "Main navigation"},
    "shell.nav.workspace": {"tr": "Çalışma alanı", "en": "Workspace"},
    "shell.nav.sources": {"tr": "Kaynaklar", "en": "Sources"},
    "shell.nav.enroll": {"tr": "Kayıt", "en": "Enrolment"},
    "shell.nav.analyze": {"tr": "Analiz", "en": "Analysis"},
    "shell.nav.stt": {"tr": "Konuşmadan metne", "en": "Speech to text"},
    "shell.nav.tts": {"tr": "Metinden konuşma", "en": "Text to speech"},
    "shell.nav.emotion": {"tr": "Duygu", "en": "Emotion"},
    "shell.nav.source_analysis": {"tr": "Kaynak analizi", "en": "Source analysis"},
    "shell.nav.jobs": {"tr": "İşler", "en": "Jobs"},
    "shell.nav.catalog": {"tr": "Katalog", "en": "Catalog"},
    "shell.nav.benchmark": {"tr": "Doğrulama", "en": "Benchmark"},
    "shell.nav.admin": {"tr": "Yönetim", "en": "Administration"},
    "shell.theme_to_dark": {"tr": "Koyu temaya geç", "en": "Switch to dark theme"},
    "shell.theme_to_light": {"tr": "Açık temaya geç", "en": "Switch to light theme"},
    "shell.footer_tagline": {
        "tr": "Operatör ve yönetici arayüzü",
        "en": "Operator and administrator interface",
    },
    "shell.lang_label": {"tr": "Arayüz dili", "en": "Interface language"},

    # --- shared actions ----------------------------------------------------
    "common.refresh": {"tr": "Yenile", "en": "Refresh"},
    "common.refreshing": {"tr": "Yenileniyor…", "en": "Refreshing…"},
    "common.save": {"tr": "Kaydet", "en": "Save"},
    "common.apply": {"tr": "Uygula", "en": "Apply"},
    "common.cancel": {"tr": "Vazgeç", "en": "Cancel"},
    "common.delete": {"tr": "Sil", "en": "Delete"},
    "common.path": {"tr": "Yol", "en": "Path"},
    "common.type": {"tr": "Tür", "en": "Type"},
    "common.status": {"tr": "Durum", "en": "Status"},
    "common.actions": {"tr": "Eylemler", "en": "Actions"},
    "common.select_all": {"tr": "Tümünü seç", "en": "Select all"},
    "common.deselect_all": {"tr": "Seçimi kaldır", "en": "Deselect all"},
    "common.none": {"tr": "Kayıt yok.", "en": "No records."},

    # --- units -------------------------------------------------------------
    # Short duration suffixes used by the `duration` filter and the speaker
    # timeline tooltip. Presentation only, so they follow the page locale.
    "unit.hour": {"tr": "sa", "en": "h"},
    "unit.minute": {"tr": "dk", "en": "min"},
    "unit.second": {"tr": "sn", "en": "s"},

    # --- sources -----------------------------------------------------------
    "src.title": {"tr": "Veri kaynakları", "en": "Data sources"},
    "src.lede": {
        "tr": "Yalnızca izinli veri kökleri içindeki klasörleri ve veritabanlarını kaydedin.",
        "en": "Register only folders and databases inside the allowed data roots.",
    },
    "src.back": {"tr": "Çalışma alanına dön", "en": "Back to the workspace"},
    "src.new": {"tr": "Yeni kaynak", "en": "New source"},
    "src.add": {"tr": "Kaynak ekle", "en": "Add source"},
    "src.inventory": {"tr": "Envanter", "en": "Inventory"},
    "src.registered": {"tr": "Kayıtlı kaynaklar", "en": "Registered sources"},
    "src.tablet_eyebrow": {"tr": "Tablet uyumlu seçim", "en": "Tablet-friendly selection"},
    "src.allowed": {"tr": "İzinli kaynaklar", "en": "Allowed sources"},
    "src.open_folders": {"tr": "Klasörleri aç", "en": "Browse folders"},
    "src.open_databases": {"tr": "Veritabanlarını aç", "en": "Browse databases"},
    "src.browser_help": {
        "tr": (
            "Sunucudaki dosya seçme penceresine ihtiyaç duymadan izinli kökler içinde klasör "
            "ve SQLite veritabanı gezinin."
        ),
        "en": (
            "Browse folders and SQLite databases inside the allowed roots without the "
            "server-side file dialog."
        ),
    },

    "src.table_caption": {"tr": "Kayıtlı veri kaynakları", "en": "Registered data sources"},
    "src.col.source": {"tr": "Kaynak", "en": "Source"},
    "src.col.summary": {"tr": "Özet", "en": "Summary"},
    "src.empty.title": {"tr": "Henüz kaynak yok", "en": "No sources yet"},
    "src.empty.help": {
        "tr": "Başlamak için yukarıdaki formdan bir klasör veya SQLite veritabanı ekleyin.",
        "en": "Add a folder or SQLite database with the form above to get started.",
    },
    "src.builtin": {"tr": "Yerleşik kayıt", "en": "Built-in record"},
    "src.files": {"tr": "dosya", "en": "files"},
    "src.speakers": {"tr": "konuşmacı", "en": "speakers"},
    "src.profiles": {"tr": "profil", "en": "profiles"},
    "src.action_enroll": {"tr": "Kayıt", "en": "Register"},
    "src.action_analyze": {"tr": "Analiz", "en": "Analyse"},
    "src.disable": {"tr": "Devre dışı bırak", "en": "Disable"},
    "src.enable": {"tr": "Etkinleştir", "en": "Enable"},
    "src.remove_confirm": {
        "tr": "Bu kaynağı kaldırmak istediğinize emin misiniz?",
        "en": "Are you sure you want to remove this source?",
    },
    "src.remove": {"tr": "Kaldır", "en": "Remove"},
    "src.show_inventory": {"tr": "Envanteri göster", "en": "Show inventory"},
    "src.first_20": {"tr": "İlk 20 kayıt gösteriliyor.", "en": "Showing the first 20 records."},
    "src.no_speakers": {
        "tr": "Bu kaynakta listelenebilir konuşmacı bulunamadı.",
        "en": "No listable speaker was found in this source.",
    },
    "src.disabled_notice": {
        "tr": (
            "“{name}” kaynağı şu anda kullanılamıyor; devre dışı bırakılmış veya "
            "kaldırılmış olabilir. Etkin bir kaynak seçin."
        ),
        "en": (
            "The source “{name}” cannot be used right now; it may be disabled or "
            "removed. Choose an active source."
        ),
    },
    "src.parent_folder": {"tr": "Üst klasör", "en": "Parent folder"},
    "src.roots": {"tr": "Veri kökleri", "en": "Data roots"},
    "src.path_label": {"tr": "Gezinilecek yol", "en": "Path to browse"},
    "src.path_ph": {
        "tr": "Klasör yolu yazın ve Git'e basın",
        "en": "Type a folder path and press Go",
    },
    "src.go": {"tr": "Git", "en": "Go"},
    "src.browse_error": {
        "tr": "Bu konum açılamadı: {detail}",
        "en": "This location could not be opened: {detail}",
    },
    "src.action_edit": {"tr": "Düzenle", "en": "Edit"},
    "src.select_here": {"tr": "Bu konumu seç", "en": "Select this location"},
    "src.select_folder": {"tr": "Bu klasörü seç", "en": "Select this folder"},
    "src.select_database": {"tr": "Bu veritabanını seç", "en": "Select this database"},
    "src.empty_folder": {
        "tr": "Bu klasörde gösterilecek öğe yok.",
        "en": "Nothing to show in this folder.",
    },
    "src.no_js_help": {
        "tr": "JavaScript kullanılamıyorsa yolu Kaynak ekleme formuna yazabilirsiniz.",
        "en": "Without JavaScript you can type the path into the add-source form.",
    },
    "src.form.name": {"tr": "Görünen ad", "en": "Display name"},
    "src.form.name_ph": {"tr": "Ör. Çağrı kayıtları", "en": "e.g. Call recordings"},
    "src.form.path": {"tr": "Veri kaynağı yolu", "en": "Data source path"},
    "src.form.path_help": {
        "tr": "Sunucudaki mutlak yol. Yalnızca izinli veri kökleri kabul edilir.",
        "en": "An absolute path on the server. Only allowed data roots are accepted.",
    },
    "src.form.folder": {"tr": "Klasör", "en": "Folder"},
    "src.form.database": {"tr": "SQLite veritabanı", "en": "SQLite database"},
    "src.form.layout": {"tr": "Klasör düzeni", "en": "Folder layout"},
    "src.form.layout_auto": {"tr": "Otomatik algıla", "en": "Detect automatically"},
    "src.form.layout_flat": {"tr": "Düz / konuşmacı klasörleri", "en": "Flat / speaker folders"},
    "src.form.layout_owner": {
        "tr": "Sahip klasörleri / karışık kayıtlar",
        "en": "Owner folders / mixed recordings",
    },
    "src.form.layout_gsm": {"tr": "GSM / iki taraf", "en": "GSM / two-party"},
    "src.form.pattern": {
        "tr": "Konuşmacı kimliği deseni (isteğe bağlı)",
        "en": "Speaker ID pattern (optional)",
    },
    "src.form.pattern_ph": {"tr": "ör. (.*)_customer", "en": "e.g. (.*)_customer"},
    "src.form.pattern_help": {
        "tr": "Yalnızca bir yakalama grubu olan düzenli ifade kullanın.",
        "en": "Use a regular expression with exactly one capture group.",
    },
    "src.form.submit": {"tr": "Kaynağı ekle", "en": "Add source"},
    "src.form.path_taken": {
        "tr": "Yol forma alındı; kaynağı eklemek için adı da doldurun.",
        "en": "The path is in the form; fill in the name too to add the source.",
    },
    "src.form.status": {
        "tr": "Eklenen kaynaklar aşağıdaki listede görünür.",
        "en": "Added sources appear in the list below.",
    },

    # --- source analysis ---------------------------------------------------
    "src_analysis.title": {"tr": "Kaynak analizi", "en": "Source analysis"},
    "src_analysis.lede": {
        "tr": (
            "Kaynaktaki kayıtların süre ve boyut dağılımını gösterir; kayıt "
            "eşiklerini ve kırpma pencerelerini veriye göre ayarlayın."
        ),
        "en": (
            "Shows the duration and size distribution of a source's recordings, so "
            "registration cut-offs and crop windows can be tuned to the data."
        ),
    },
    "src_analysis.unreadable": {"tr": "Okunamayan", "en": "Unreadable"},
    "src_analysis.total_size": {"tr": "Toplam boyut", "en": "Total size"},
    "src_analysis.folder_only": {
        "tr": "Dağılım analizi yalnızca klasör kaynakları için kullanılabilir.",
        "en": "Distribution analysis is only available for folder sources.",
    },
    "src_analysis.no_files": {
        "tr": "Bu kaynakta okunabilir ses dosyası bulunamadı.",
        "en": "No readable audio file was found in this source.",
    },
    "src_analysis.empty.title": {
        "tr": "Analiz için kaynak seçin",
        "en": "Choose a source to analyse",
    },
    "src_analysis.empty.help": {
        "tr": "Dağılımı görmek için yukarıdaki formdan bir klasör kaynağı seçin.",
        "en": "Pick a folder source with the form above to see its distribution.",
    },
    "src_analysis.duration_eyebrow": {"tr": "Dağılım", "en": "Distribution"},
    "src_analysis.duration_title": {"tr": "Kayıt süreleri", "en": "Recording durations"},
    "src_analysis.duration_chart_aria": {
        "tr": "Kayıt süresi dağılımı",
        "en": "Recording duration distribution",
    },
    "src_analysis.size_title": {"tr": "Kayıt boyutları", "en": "Recording sizes"},
    "src_analysis.size_chart_aria": {
        "tr": "Kayıt boyutu dağılımı",
        "en": "Recording size distribution",
    },
    "src_analysis.distributions_title": {
        "tr": "Kayıt süreleri ve boyutları",
        "en": "Recording length and size",
    },
    "src_analysis.folders_eyebrow": {"tr": "Klasörler", "en": "Folders"},
    "src_analysis.folders_title": {"tr": "Alt klasörlere göz at", "en": "Browse subfolders"},
    "src_analysis.breadcrumb_aria": {
        "tr": "Geçerli klasör yolu",
        "en": "Current folder path",
    },
    "src_analysis.no_subfolders": {
        "tr": "Bu klasörde alt klasör yok; dağılım bu klasörün kendisini gösterir.",
        "en": "This folder has no subfolders; the distribution covers this folder itself.",
    },
    "src_analysis.folder_total": {
        "tr": "{count} alt klasör",
        "en": "{count} subfolders",
    },
    "src_analysis.pagination_aria": {
        "tr": "Alt klasör sayfalama",
        "en": "Subfolder pagination",
    },
    "src_analysis.page_prev": {"tr": "Önceki", "en": "Previous"},
    "src_analysis.page_next": {"tr": "Sonraki", "en": "Next"},
    "src_analysis.stat.min": {"tr": "En kısa", "en": "Shortest"},
    "src_analysis.stat.median": {"tr": "Medyan", "en": "Median"},
    "src_analysis.stat.mean": {"tr": "Ortalama", "en": "Mean"},
    "src_analysis.stat.p90": {"tr": "%90", "en": "90th pct"},
    "src_analysis.stat.max": {"tr": "En uzun", "en": "Longest"},
    "src_analysis.col.bucket": {"tr": "Aralık", "en": "Bucket"},
    "src_analysis.col.count": {"tr": "Dosya sayısı", "en": "File count"},
    "src_analysis.col.share": {"tr": "Pay", "en": "Share"},
    "src_analysis.col.setting": {"tr": "Ayar", "en": "Setting"},
    "src_analysis.col.value": {"tr": "Değer", "en": "Value"},
    "src_analysis.col.effect": {"tr": "Etki", "en": "Effect"},
    "src_analysis.cutoff_eyebrow": {"tr": "Kayıt eşikleri", "en": "Registration cut-offs"},
    "src_analysis.cutoff_title": {
        "tr": "Eşikler ve kesme noktaları",
        "en": "Cut-offs and crop windows",
    },
    "src_analysis.cutoff_help": {
        "tr": (
            "Kayıt işlemi bu kaynak üzerinde çalışsa idi hangi kayıtlar atlanır, "
            "reddedilir veya kırpılırdı? Etkiler geçerli yapılandırmadan hesaplanır."
        ),
        "en": (
            "Which recordings would an enrolment run over this source skip, reject "
            "or crop? The effects are computed from the current configuration."
        ),
    },
    "src_analysis.cutoff.min_duration": {
        "tr": "Minimum kayıt süresi",
        "en": "Minimum file duration",
    },
    "src_analysis.cutoff.min_size": {
        "tr": "Minimum dosya boyutu",
        "en": "Minimum file size",
    },
    "src_analysis.cutoff.max_duration": {
        "tr": "Azami kayıt süresi",
        "en": "Maximum file duration",
    },
    "src_analysis.cutoff.window": {"tr": "Kırpma penceresi", "en": "Crop window"},
    "src_analysis.effect.skipped": {
        "tr": "{count} dosya atlanır (%{ratio})",
        "en": "{count} files skipped ({ratio}%)",
    },
    "src_analysis.effect.over_max": {
        "tr": "{count} dosya sınırın üzerinde (%{ratio}); politika: {policy}",
        "en": "{count} files over the limit ({ratio}%); policy: {policy}",
    },
    "src_analysis.effect.over_max_inactive": {
        "tr": "Kırpma penceresi etkinken uygulanmaz",
        "en": "Not applied while a crop window is active",
    },
    "src_analysis.effect.window": {
        "tr": "{shorter} dosya pencereden kısa (kırpma tüm kaydı kapsar), {cropped} dosya kırpılır",
        "en": (
            "{shorter} files shorter than the window (crop covers the whole file), "
            "{cropped} files cropped"
        ),
    },
    "src_analysis.notice.many_skipped": {
        "tr": (
            "Uyarı: kayıtların %{ratio}'si {seconds} saniyelik minimum süre eşiğinin "
            "altında. Bu eşik bu kaynak için fazla yüksek olabilir; kayıtların çoğu "
            "kayıt sırasında atlanır."
        ),
        "en": (
            "Warning: %{ratio} of the recordings are below the {seconds}-second "
            "minimum duration. That cut-off may be too high for this source; most "
            "recordings would be skipped at enrolment."
        ),
    },
    "src_analysis.notice.most_within_window": {
        "tr": (
            "Uyarı: kayıtların %{ratio}'si {seconds} saniyelik kırpma penceresinden "
            "kısa. Pencere kayıtların çoğunu tümüyle kapsıyor; kırpma ayarı bu "
            "kaynakta pek işe yaramıyor olabilir."
        ),
        "en": (
            "Warning: %{ratio} of the recordings are shorter than the {seconds}-second "
            "crop window. The window already covers most recordings whole, so the "
            "crop setting may do little for this source."
        ),
    },

    # --- jobs --------------------------------------------------------------
    "jobs.eyebrow": {"tr": "Operasyonlar", "en": "Operations"},
    "jobs.title": {"tr": "İşler", "en": "Jobs"},
    "jobs.lede": {
        "tr": "Kalıcı iş geçmişi ve aktif ilerleme burada görünür.",
        "en": "The durable job history and live progress appear here.",
    },
    "jobs.selected_label": {"tr": "Seçili iş", "en": "Selected job"},
    "jobs.table_caption": {"tr": "Son işler", "en": "Recent jobs"},
    "jobs.col.phase": {"tr": "Aşama", "en": "Phase"},
    "jobs.col.progress": {"tr": "İlerleme", "en": "Progress"},
    "jobs.col.elapsed": {"tr": "Geçen süre", "en": "Elapsed"},
    "jobs.col.updated": {"tr": "Güncelleme", "en": "Updated"},
    "jobs.empty.title": {"tr": "Henüz iş yok", "en": "No jobs yet"},
    "jobs.empty.help": {
        "tr": "Kayıt ve analiz işlemleri başladığında burada listelenecek.",
        "en": "Registration and analysis jobs will be listed here once they start.",
    },

    # --- enrolment ---------------------------------------------------------
    "enr.title": {"tr": "Konuşmacı kaydı", "en": "Speaker registration"},
    "enr.lede": {
        "tr": "Kaynak envanterini kontrol edin ve kayıt işini arka planda başlatın.",
        "en": "Check the source inventory and start the registration job in the background.",
    },
    "enr.change_source": {"tr": "Kaynak değiştir", "en": "Change source"},
    "enr.pick": {"tr": "Kaynak seçimi", "en": "Source selection"},
    "enr.source_label": {"tr": "Veri kaynağı", "en": "Data source"},
    "enr.pick_placeholder": {"tr": "Kaynak seçin", "en": "Choose a source"},
    "enr.use_source": {"tr": "Kaynağı kullan", "en": "Use this source"},
    "enr.selected": {"tr": "Seçili kaynak", "en": "Selected source"},
    "enr.stat_files": {"tr": "Dosya", "en": "Files"},
    "enr.stat_duration": {"tr": "Süre", "en": "Duration"},
    "enr.unsupported_source": {
        "tr": "Bu kaynak türünde kayıt başlatılamaz. Klasör veya veritabanı kaynağı seçin.",
        "en": "Registration cannot start for this source type. Choose a folder or database source.",
    },
    "enr.scope": {"tr": "Konuşmacı kapsamı", "en": "Speaker scope"},
    "enr.scope_all": {"tr": "Tüm konuşmacılar", "en": "All speakers"},
    "enr.scope_first_n": {"tr": "İlk N konuşmacı", "en": "First N speakers"},
    "enr.scope_pick": {"tr": "Listeden seç", "en": "Pick from the list"},
    "enr.n_label": {"tr": "N değeri", "en": "N value"},
    "enr.n_help": {
        "tr": "Yalnızca “İlk N” seçiliyken kullanılır.",
        "en": "Used only when “First N” is selected.",
    },
    "enr.n_ph": {"tr": "Örneğin 25", "en": "For example 25"},
    "enr.pick_from_list": {"tr": "Listeden seçim", "en": "Selection from the list"},
    "enr.first_200": {
        "tr": (
            "İlk 200 kayıt gösteriliyor; tümünü almak için “Tüm konuşmacılar” seçeneğini "
            "kullanın."
        ),
        "en": "Showing the first 200 records; choose “All speakers” to take all of them.",
    },
    "enr.gsm_mode": {"tr": "GSM kayıt modu", "en": "GSM registration mode"},
    "enr.gsm_roles": {"tr": "Kanal / rol bazlı", "en": "Channel / role based"},
    "enr.gsm_split": {"tr": "Kayıt bazlı çok konuşmacı", "en": "Recording based, multi-speaker"},
    "enr.fixed_channel": {"tr": "Sabit kanal indeksi", "en": "Fixed channel index"},
    "enr.fixed_channel_help": {
        "tr": "İsteğe bağlı; çoğu kaynakta boş bırakın.",
        "en": "Optional; leave empty for most sources.",
    },
    "enr.start": {"tr": "Kaydı başlat", "en": "Start registration"},
    "enr.to_analysis": {"tr": "Analize geç", "en": "Go to analysis"},
    "enr.background_note": {
        "tr": (
            "İş arka planda çalışır; ilerleme ve sonuç aşağıda görünür,"
            " İşler sayfasında saklanır."
        ),
        "en": (
            "The job runs in the background; progress and result appear below"
            " and are kept on the Jobs page."
        ),
    },
    "enr.no_speakers": {
        "tr": "Bu kaynakta kaydedilebilir konuşmacı bulunamadı.",
        "en": "No registerable speaker was found in this source.",
    },
    "enr.empty.title": {"tr": "Önce bir kaynak seçin", "en": "Choose a source first"},
    "enr.empty.help": {
        "tr": "Kaynak bağlamı olmadan kayıt işlemi başlatılamaz.",
        "en": "Registration cannot start without a source context.",
    },

    # --- enrolment record filters (per-source quick set) ---------------------
    "enr.filters.title": {"tr": "Kayıt filtreleri", "en": "Record filters"},
    "enr.filters.help": {
        "tr": (
            "Bu kaynak için hızlı filtreler; boş bırakılan alanlar genel ses "
            "yapılandırmasını izler. Yalnızca kaydedilen değerler kayıt "
            "işlemlerine uygulanır."
        ),
        "en": (
            "A quick set for this source; blank fields follow the global audio "
            "configuration. Only saved values are applied to registration runs."
        ),
    },
    "enr.filters.min_duration": {"tr": "Asgari süre", "en": "Minimum duration"},
    "enr.filters.min_size": {"tr": "Asgari dosya boyutu", "en": "Minimum file size"},
    "enr.filters.max_duration": {"tr": "Azami süre", "en": "Maximum duration"},
    "enr.filters.over_policy": {"tr": "Süre aşımlarında", "en": "Over-duration policy"},
    "enr.filters.unit_seconds": {"tr": "saniye", "en": "seconds"},
    "enr.filters.inherit": {"tr": "Geneli izle", "en": "Follow global"},
    "enr.filters.policy_reject": {"tr": "Kaydı atla", "en": "Skip the recording"},
    "enr.filters.policy_truncate": {"tr": "Sınırda kes", "en": "Truncate at the limit"},
    "enr.filters.crop_origin": {"tr": "Kırpma başlangıcı", "en": "Crop origin"},
    "enr.filters.crop_full": {"tr": "Kırpmadan tümü", "en": "Full, no crop"},
    "enr.filters.crop_head": {"tr": "Baştan al", "en": "From the head"},
    "enr.filters.crop_tail": {"tr": "Sondan al", "en": "From the tail"},
    "enr.filters.crop_seconds": {"tr": "Kırpma penceresi", "en": "Crop window"},
    "enr.filters.save": {"tr": "Filtreleri kaydet", "en": "Save filters"},
    "enr.filters.reset": {"tr": "Sıfırla", "en": "Reset filters"},
    "enr.filters.preview_title": {"tr": "Beklenen etki", "en": "Predicted effect"},
    "enr.filters.preview_scanned": {
        "tr": "{count} okunabilir kayıt tarandı.",
        "en": "{count} readable recordings scanned.",
    },
    "enr.filters.preview_no_window": {
        "tr": "Kırpma penceresi kapalı",
        "en": "No crop window is active",
    },
    "enr.filters.preview_unavailable": {
        "tr": "Bu kaynak için önizleme hesaplanamıyor.",
        "en": "Preview is not available for this source.",
    },

    # --- analysis ----------------------------------------------------------
    "ana.title": {"tr": "Ses analizi", "en": "Audio analysis"},
    "ana.lede": {
        "tr": "Kaynaktan bir dosya seçin, işlemi başlatın ve sonucu kalıcı iş kaydından inceleyin.",
        "en": (
            "Pick a file from the source, start the operation, and review the result in the "
            "durable job record."
        ),
    },
    "ana.back_enroll": {"tr": "Kayıt adımına dön", "en": "Back to the registration step"},
    "ana.file": {"tr": "Ses dosyası", "en": "Audio file"},
    "ana.pick_file": {"tr": "Dosya seçin", "en": "Choose a file"},
    "ana.first_files": {
        "tr": "İlk {shown} dosya listeleniyor; kaynakta {total} ses dosyası var.",
        "en": "Showing the first {shown} files; the source holds {total} audio files.",
    },
    "ana.operation": {"tr": "İşlem", "en": "Operation"},
    "ana.op.identify": {"tr": "Kimlik tespiti", "en": "Identification"},
    "ana.op.verify": {"tr": "Doğrulama", "en": "Verification"},
    "ana.op.process": {"tr": "İşleme / segmentler", "en": "Processing / segments"},
    "ana.op.emotion": {"tr": "Duygu analizi", "en": "Emotion analysis"},
    "ana.op.transcribe": {"tr": "Metne dönüştürme", "en": "Transcription"},
    "ana.op.identify.help": {
        "tr": "Kayıtlı konuşmacılarla eşleşme sıralaması",
        "en": "Ranked matches against enrolled speakers",
    },
    "ana.op.verify.help": {
        "tr": "Tek konuşmacı için eşleşme kararı",
        "en": "One speaker, one match decision",
    },
    "ana.op.process.help": {
        "tr": "Konuşmacı ayrıştırma ve segmentler",
        "en": "Diarized segments per speaker",
    },
    "ana.op.emotion.help": {
        "tr": "Pencere bazlı duygu ve sentiment",
        "en": "Per-window emotion and sentiment",
    },
    "ana.op.transcribe.help": {
        "tr": "Sesten metne döküm",
        "en": "Speech-to-text transcript",
    },
    "imp.title": {"tr": "Dosya içe aktar", "en": "Import a file"},
    "imp.lede": {
        "tr": "Bilgisayarınızdaki bir sesi ya da bir bağlantıyı içe aktarın. Dosya "
        "içe aktarılanlar klasörüne kaydedilir; kaynak seçtikten sonra listeden "
        "seçilebilir.",
        "en": "Bring in audio from your machine or from a link. The file is saved into "
        "the imports folder, where you can pick it after choosing a source.",
    },
    "imp.file": {"tr": "Ses dosyası", "en": "Audio file"},
    "imp.upload": {"tr": "Yükle", "en": "Upload"},
    "imp.upload_hint": {
        "tr": "En fazla {limit} MB. Okunamayan biçimler (m4a, webm) analiz için "
        "ses.transcoder=ffmpeg ayarına ihtiyaç duyar.",
        "en": "Up to {limit} MB. Containers the analysis path cannot read (m4a, webm) "
        "need audio.transcoder=ffmpeg.",
    },
    "imp.url": {"tr": "Bağlantı", "en": "Link"},
    "imp.fetch": {"tr": "Getir", "en": "Fetch"},
    "imp.url_hint": {
        "tr": "Tek bir kayıt bağlantısı yapıştırın (YouTube veya doğrudan ses adresi). "
        "Oynatma listeleri kabul edilmez.",
        "en": "Paste a link to a single recording (YouTube or a direct audio URL). "
        "Playlists are not accepted.",
    },
    "imp.done": {
        "tr": "Dosya içe aktarıldı; aşağıdan işlemi seçip analizi başlatabilirsiniz.",
        "en": "The file was imported; pick an operation below to start the analysis.",
    },
    "error.import_disabled": {
        "tr": "Dosya içe aktarma kapalı.",
        "en": "File import is disabled.",
    },
    "error.import_no_file": {
        "tr": "Bir ses dosyası seçilmedi.",
        "en": "No audio file was chosen.",
    },
    "error.import_no_url": {
        "tr": "Bir bağlantı girilmedi.",
        "en": "No link was given.",
    },
    "error.import_too_large": {
        "tr": "Dosya api.max_upload_bytes sınırını aşıyor.",
        "en": "The file exceeds the api.max_upload_bytes limit.",
    },
    "error.import_url_disabled": {
        "tr": "Bağlantıdan içe aktarma kapalı; Ayarlar'da api.import_url_enabled "
        "değerini açın.",
        "en": "URL import is disabled; enable api.import_url_enabled in Settings.",
    },
    "ana.metric": {"tr": "Benzetme ölçütü", "en": "Similarity metric"},
    "ana.metric_hint": {
        "tr": "Puan ve karar eşiği bu ölçütün kendi ölçeğindedir; {metric} seçili.",
        "en": "Scores and the decision threshold are on this metric's own scale; "
        "{metric} is selected.",
    },
    "ana.verify_speaker": {"tr": "Doğrulama konuşmacısı", "en": "Verification speaker"},
    "ana.verify_speaker_pick": {
        "tr": "Konuşmacı seçin",
        "en": "Choose a speaker",
    },
    "ana.verify_no_speakers": {
        "tr": "Doğrulama için önce bir konuşmacı kaydetmelisiniz.",
        "en": "Enroll a speaker before verifying.",
    },
    "ana.start": {"tr": "Analizi başlat", "en": "Start analysis"},
    "ana.back_enroll_short": {"tr": "Kayda dön", "en": "Back to registration"},
    "ana.background_note": {
        "tr": (
            "İş arka planda çalışır; ilerleme ve sonuç aşağıda görünür,"
            " İşler sayfasında saklanır."
        ),
        "en": (
            "The job runs in the background; progress and result appear below"
            " and stay on the Jobs page."
        ),
    },
    "ana.preview": {"tr": "Dosya önizleme:", "en": "File preview:"},
    "ana.preview_help": {
        "tr": "seçili dosyayı aşağıdaki yerel oynatıcıdan dinleyebilirsiniz.",
        "en": "you can listen to the selected file in the local player below.",
    },
    "ana.no_files": {
        "tr": (
            "Bu kaynakta analiz edilebilir ses dosyası bulunamadı veya kaynak türü dosya "
            "analizi desteklemiyor."
        ),
        "en": (
            "No analysable audio file was found in this source, or the source type does not "
            "support file analysis."
        ),
    },
    "ana.empty.title": {"tr": "Analiz için kaynak seçin", "en": "Choose a source to analyse"},
    "ana.empty.help": {
        "tr": "Kaynak seçtiğinizde dosya ve işlem alanları burada açılacak.",
        "en": "The file and operation fields open here once you choose a source.",
    },

    # --- catalog -----------------------------------------------------------
    "cat.eyebrow": {"tr": "İkincil alan", "en": "Secondary area"},
    "cat.title": {"tr": "Konuşmacı kataloğu", "en": "Speaker catalog"},
    "cat.lede": {
        "tr": "Kayıtlı konuşmacıları, referansları ve bütünlük kontrollerini yönetin.",
        "en": "Manage registered speakers, their references and the integrity checks.",
    },
    "cat.search": {"tr": "Ara", "en": "Search"},
    "cat.search_ph": {"tr": "Kimlik veya görünen ad", "en": "ID or display name"},
    "cat.show_inactive": {"tr": "Pasif kayıtları göster", "en": "Show inactive records"},
    "cat.filter": {"tr": "Filtrele", "en": "Filter"},
    "cat.clear": {"tr": "Temizle", "en": "Clear"},
    "cat.search_hint": {
        "tr": "Yazdıkça filtrelenir.",
        "en": "Filters as you type.",
    },
    "cat.searching": {"tr": "Aranıyor…", "en": "Searching…"},
    "cat.health": {"tr": "Sağlık", "en": "Health"},
    "cat.integrity": {"tr": "Bütünlük ve kapsama", "en": "Integrity and coverage"},
    "cat.active_profiles": {"tr": "aktif profil", "en": "active profiles"},
    "cat.check.config": {"tr": "Ayar uyumu", "en": "Configuration match"},
    "cat.check.thin": {"tr": "İnce kayıtlar", "en": "Thin recordings"},
    "cat.check.coverage": {"tr": "Model kapsamı", "en": "Model coverage"},
    "cat.suggested_action": {"tr": "Önerilen işlem:", "en": "Suggested action:"},
    "cat.check.duplicates": {"tr": "Yinelenen kayıtlar", "en": "Duplicate records"},
    "cat.dup.check": {"tr": "Yinelenenleri denetle", "en": "Check for duplicates"},
    "cat.dup.category": {"tr": "Katalog bakımı", "en": "Catalog maintenance"},
    "cat.dup.title": {"tr": "Yinelenen kayıtlar", "en": "Possible duplicates"},
    "cat.dup.lede": {
        "tr": "Her konuşmacıyı imzasına göre katalogla karşılaştırır; benzer imzalı kayıtları "
        "listeler ve tek kayda birleştirme önerir.",
        "en": "Compares every speaker signature against the catalog, lists near-identical "
        "records and offers to merge them into one.",
    },
    "cat.dup.auto_merge_all": {
        "tr": "Tüm adayları birleştir",
        "en": "Merge all candidates",
    },
    "cat.dup.auto_merge_all_confirm": {
        "tr": (
            "Tüm aday konuşmacı çiftleri birleştirilecek. Bu geri alınamaz:"
            " ses kayıtları taşınır ve ayrı konuşmacılar katalogdan silinir."
        ),
        "en": (
            "Every candidate speaker pair will be merged. This cannot be undone:"
            " audio is moved and separate speakers are removed from the catalog."
        ),
    },
    "cat.dup.merge_selected_confirm": {
        "tr": (
            "Seçilen çiftler birleştirilecek. Bu geri alınamaz:"
            " ses kayıtları taşınır ve ayrı konuşmacılar katalogdan silinir."
        ),
        "en": (
            "The selected pairs will be merged. This cannot be undone:"
            " audio is moved and separate speakers are removed from the catalog."
        ),
    },
    "cat.delete_confirm": {
        "tr": "{speaker} konuşmacısını silmek istediğinize emin misiniz?",
        "en": "Are you sure you want to delete {speaker}?",
    },
    "cat.delete_reference_confirm": {
        "tr": "Bu referans kaydı silmek istediğinize emin misiniz?",
        "en": "Are you sure you want to delete this reference recording?",
    },
    "cat.bulk_delete_confirm": {
        "tr": "Seçilen konuşmacıları silmek istediğinize emin misiniz?",
        "en": "Are you sure you want to delete the selected speakers?",
    },
    "cat.dup.score": {"tr": "Benzerlik", "en": "Similarity"},
    "cat.dup.refs": {"tr": "referans", "en": "refs"},
    "cat.dup.no_duplicates": {
        "tr": "Birbirine benzeyen iki farklı konuşmacı bulunamadı.",
        "en": "No two different speakers were found to be similar.",
    },
    "cat.dup.disabled": {
        "tr": "Yinelenen denetimi devre dışı; yinelenen denetimi yapılandırmada etkinleştirin.",
        "en": "Duplicate detection is disabled; enable it in the configuration.",
    },
    "cat.dup.matches": {"tr": "Benzer imzalı eşleşmeler", "en": "Similar-signature matches"},
    "cat.dup.kind": {"tr": "Tür", "en": "Kind"},
    "cat.dup.kind.cluster": {
        "tr": "otomatik birleştirilebilir",
        "en": "auto-mergeable",
    },
    "cat.dup.kind.suggestion": {"tr": "öneri", "en": "suggestion"},
    "cat.dup.select_match": {"tr": "eşleşmeyi seç:", "en": "select match"},
    "cat.dup.min_score": {"tr": "En az benzerlik", "en": "Minimum similarity"},
    "cat.dup.min_score_hint": {
        "tr": "Bu değerin üzerindeki eşleşmeler seçilir.",
        "en": "Matches scoring at or above this value are selected.",
    },
    "cat.dup.min_score_reset": {
        "tr": "Eşiğe dön",
        "en": "Back to threshold",
    },
    "cat.dup.select_all": {"tr": "Tümünü seç", "en": "Select all"},
    "cat.dup.deselect_all": {"tr": "Seçimi kaldır", "en": "Deselect all"},
    "cat.dup.selection_count": {
        "tr": "{selected}/{total} eşleşme seçildi",
        "en": "{selected} of {total} matches selected",
    },
    "cat.dup.shown_of_total": {
        "tr": "{total} eşleşmenin {shown} tanesi gösteriliyor.",
        "en": "Showing {shown} of {total} matches.",
    },
    "cat.dup.no_matches_above": {
        "tr": "Bu benzerlik değerinin üzerinde eşleşme yok.",
        "en": "No match scores at or above this similarity.",
    },
    "cat.dup.merge_selected": {"tr": "Seçilenleri birleştir", "en": "Merge selected"},
    "cat.dup.merge_selected_hint": {
        "tr": "İşaretlenen eşleşmeler birbirine bağlıysa tek adımda birlikte birleştirilir; "
        "her grupta en çok referansı olan konuşmacı korunur.",
        "en": "Ticked matches that share a speaker are merged together in one step; each "
        "group keeps the speaker with the most references.",
    },
    "cat.dup.listen": {"tr": "Kaydı dinle", "en": "Listen to the recording"},
    "cat.dup.recording": {"tr": "Kayıt", "en": "Recording"},
    "cat.dup.audio_missing": {
        "tr": "bağlı kayıt yok",
        "en": "no linked recording",
    },
    "cat.dup.idle": {
        "tr": "Denetim henüz çalıştırılmadı.",
        "en": "The check has not been run yet.",
    },
    "cat.no_issues": {
        "tr": "Bütünlük kontrollerinde bir sorun bulunmadı.",
        "en": "The integrity checks found no problem.",
    },
    "cat.no_report": {
        "tr": "Bütünlük raporu hesaplanamadı; katalog kayıtları yine de listelenebilir.",
        "en": "The integrity report could not be computed; the catalog records are still listed.",
    },
    "cat.bulk_label": {"tr": "Seçili kayıtlar için işlem", "en": "Action for the selected records"},
    "cat.bulk_scope_page": {"tr": "bu sayfadakilere", "en": "on this page"},
    "cat.index_aria": {"tr": "Konuşmacı baş harfi", "en": "Speaker initial"},
    "cat.index_all": {"tr": "Tümü", "en": "All"},
    "cat.index_letter": {"tr": "{count} konuşmacı", "en": "{count} speakers"},
    "cat.index_no_letter": {
        "tr": "“{letter}” ile başlayan konuşmacı yok",
        "en": "No speaker starts with “{letter}”",
    },
    "cat.page_of": {"tr": "sayfa {page} / {pages}", "en": "page {page} of {pages}"},
    "cat.pagination_aria": {"tr": "Konuşmacı sayfaları", "en": "Speaker pages"},
    "cat.restore": {"tr": "Geri al", "en": "Restore"},
    "cat.purge": {"tr": "Kalıcı olarak sil", "en": "Purge permanently"},
    "cat.purge_confirm": {
        "tr": (
            "{speaker} konuşmacısının tüm verileri (profiller, referanslar, geçmiş ve "
            "saklanan ses kayıtları) geri alınamaz şekilde silinecek. Devam etmek "
            "istediğinize emin misiniz?"
        ),
        "en": (
            "Every trace of {speaker} (profiles, references, run history and retained "
            "recordings) will be deleted irreversibly. Are you sure you want to continue?"
        ),
    },
    "cat.table_caption": {"tr": "Konuşmacı kataloğu", "en": "Speaker catalog"},
    "cat.select": {"tr": "Seç", "en": "Select"},
    "cat.models": {"tr": "Modeller", "en": "Models"},
    "cat.actions": {"tr": "İşlemler", "en": "Actions"},
    "cat.select_speaker": {"tr": "şu konuşmacıyı seç:", "en": "select speaker"},
    "cat.mismatch": {"tr": "Ayar uyuşmazlığı", "en": "Configuration mismatch"},
    "cat.active": {"tr": "Aktif", "en": "Active"},
    "cat.inactive": {"tr": "Pasif", "en": "Inactive"},
    "cat.no_profile": {"tr": "Profil yok", "en": "No profile"},
    "cat.edit": {"tr": "Düzenle", "en": "Edit"},
    "enr.form_display_name": {"tr": "Görünen ad", "en": "Display name"},
    "cat.tag": {"tr": "Etiketle", "en": "Tag"},
    "cat.empty.title": {"tr": "Kayıt bulunamadı", "en": "No record found"},
    "cat.nomatch.title": {
        "tr": "“{query}” ile eşleşen konuşmacı yok",
        "en": "No speaker matches “{query}”",
    },
    "cat.nomatch.help": {
        "tr": "Aramayı temizleyin veya farklı bir kimlik ya da görünen ad deneyin.",
        "en": "Clear the search or try a different ID or display name.",
    },
    "cat.empty.help": {
        "tr": "Arama kriterlerinizi değiştirin veya yeni bir konuşmacı kaydı oluşturun.",
        "en": "Change your search criteria or create a new speaker record.",
    },
    "cat.references": {"tr": "Referanslar", "en": "References"},
    "cat.close": {"tr": "Kapat", "en": "Close"},
    "cat.ref_caption": {"tr": "Referans kayıtları", "en": "Reference records"},
    "cat.ref.source": {"tr": "Kaynak", "en": "Source"},
    "cat.ref.channel": {"tr": "Kanal", "en": "Channel"},
    "cat.ref.duration": {"tr": "Süre", "en": "Duration"},
    "cat.ref.quality": {"tr": "Kalite", "en": "Quality"},
    "cat.no_refs": {
        "tr": "Bu konuşmacı için referans kaydı yok.",
        "en": "There is no reference record for this speaker.",
    },

    # --- speaker detail ----------------------------------------------------
    "spk.eyebrow": {"tr": "Konuşmacı detayı", "en": "Speaker detail"},
    "spk.back_catalog": {"tr": "Kataloğa dön", "en": "Back to catalog"},
    "spk.open_detail": {"tr": "Detayı aç", "en": "Open detail"},
    "spk.inactive": {
        "tr": "Bu konuşmacı silinmiş olarak işaretli. Birleştirme veya geri alma "
        "kararından önce kaydı inceleyebilirsiniz.",
        "en": "This speaker is marked deleted. Inspect the record before a merge or "
        "restore decision.",
    },
    "spk.identity_category": {"tr": "Temel bilgiler", "en": "General information"},
    "spk.identity": {"tr": "Kimlik", "en": "Identity"},
    "spk.created": {"tr": "Eklenme", "en": "Added"},
    "spk.added": {"tr": "Eklenme", "en": "Added"},
    "spk.profiles": {"tr": "Modeller", "en": "Models"},
    "spk.dimension": {"tr": "Boyut", "en": "Dimension"},
    "spk.active_model": {"tr": "Etkin model", "en": "Active model"},
    "spk.other_model": {"tr": "Diğer model", "en": "Other model"},
    "spk.no_profiles": {
        "tr": "Bu konuşmacı için profil yok.",
        "en": "There is no profile for this speaker.",
    },
    "spk.recordings_used": {
        "tr": "Kullanılan kayıtlar",
        "en": "Recordings used",
    },
    "spk.folder": {"tr": "Klasör", "en": "Folder"},
    "spk.activity": {"tr": "Konuşma oranı", "en": "Activity"},
    "spk.clipping": {"tr": "Kırpılma", "en": "Clipping"},
    "spk.outside_source": {
        "tr": "Kayıtlı bir kaynaktan değil (CLI veya yükleme).",
        "en": "Not from a registered source (CLI or upload).",
    },
    "spk.path_missing": {
        "tr": "(dosya artık yok)",
        "en": "(file is no longer there)",
    },
    "spk.source_gone": {
        "tr": "(kaynak kaldırılmış)",
        "en": "(source has been removed)",
    },
    "spk.listen": {"tr": "Referans kayıtlarını dinle", "en": "Listen to reference recordings"},
    "spk.settings_category": {"tr": "Yapılandırma geçmişi", "en": "Configuration history"},
    "spk.settings": {"tr": "Kayıt ayarları", "en": "Enrollment settings"},
    "spk.settings_hint": {
        "tr": "Bu konuşmacının en son referansı hangi ayarlarla kaydedildi? Karşılaştırma "
        "o referansın kendi değerleriyle, çalışan yapılandırmaya karşı yapılır.",
        "en": "Which settings this speaker's newest reference was enrolled under. "
        "The comparison is that reference's own values against the running "
        "configuration.",
    },
    "spk.mismatch": {
        "tr": "Yapılandırma farklı",
        "en": "Configuration differs",
    },
    "spk.matches": {"tr": "Yapılandırma uyuşuyor", "en": "Configuration matches"},
    "spk.parameter": {"tr": "Parametre", "en": "Parameter"},
    "spk.enrolled_with": {"tr": "Kayıtta kullanılan", "en": "Enrolled with"},
    "spk.current": {"tr": "Şu anki", "en": "Current"},
    "spk.differs": {"tr": "farklı", "en": "differs"},
    "spk.no_settings": {
        "tr": "Bu konuşmacı için kayıtlı ayar yok.",
        "en": "There is no stored setting for this speaker.",
    },
    "spk.runs_category": {"tr": "İşlem geçmişi", "en": "Operation history"},
    "spk.runs": {"tr": "Kayıt koşuları", "en": "Enrollment runs"},
    "spk.when": {"tr": "Zaman", "en": "When"},
    "spk.source": {"tr": "Kaynak", "en": "Source"},
    "spk.files": {"tr": "Dosya", "en": "Files"},
    "spk.new": {"tr": "yeni", "en": "new"},
    "spk.no_runs": {
        "tr": "Bu konuşmacıyı etkileyen kayıtlı koşu yok.",
        "en": "There is no recorded run that touched this speaker.",
    },
    "spk.run_settings": {
        "tr": "Bu koşunun tam ayarları ({when})",
        "en": "This run's full settings ({when})",
    },
    "spk.skipped_category": {"tr": "Kayıt istisnaları", "en": "Enrollment exceptions"},
    "spk.skipped": {"tr": "Atlanan kayıtlar", "en": "Skipped recordings"},
    "spk.reason": {"tr": "Gerekçe", "en": "Reason"},
    "spk.no_skipped": {
        "tr": "Bu konuşmacı için atlanan kayıt yok.",
        "en": "There is no skipped recording for this speaker.",
    },

    # --- administration ----------------------------------------------------
    "adm.settings": {"tr": "Ayarlar", "en": "Settings"},
    "adm.benchmarks": {"tr": "Benchmark geçmişi", "en": "Benchmark history"},
    "adm.system_status": {"tr": "Sistem durumu", "en": "System status"},
    "adm.lede": {
        "tr": "Operatör akışından ayrı, sunucu tarafında çalışan yönetim alanı.",
        "en": "An administration area that runs server-side, apart from the operator flow.",
    },
    "adm.sections_label": {"tr": "Yönetim bölümleri", "en": "Administration sections"},
    "adm.runtime": {"tr": "Çalışma zamanı", "en": "Runtime"},
    "adm.app_device": {"tr": "Uygulama cihazı", "en": "Application device"},
    "adm.embedding_provider": {"tr": "Embedding sağlayıcısı", "en": "Embedding provider"},
    "adm.embedding_model": {"tr": "Embedding modeli", "en": "Embedding model"},
    "adm.search_backend": {"tr": "Arama arka ucu", "en": "Search backend"},
    "adm.search_metric": {"tr": "Eşleşme ölçütü", "en": "Match metric"},
    "adm.inference_executor": {"tr": "Inference yürütücüsü", "en": "Inference executor"},
    "adm.executor_subprocess": {"tr": "Alt süreç", "en": "Subprocess"},
    "adm.executor_inline": {"tr": "Satır içi", "en": "Inline"},
    "adm.max_concurrent_jobs": {
        "tr": "Azami eşzamanlı iş",
        "en": "Maximum concurrent jobs",
    },
    "adm.max_writer_jobs": {
        "tr": "Azami eşzamanlı yazıcı iş",
        "en": "Maximum concurrent writer jobs",
    },
    "adm.intra_job_workers": {
        "tr": "İş içi paralel işçi sayısı",
        "en": "Intra-job parallel workers",
    },
    "adm.max_upload": {"tr": "Azami yükleme boyutu (bayt)", "en": "Maximum upload size (bytes)"},
    "adm.allow_local_dialog": {
        "tr": "Yerel dosya seçiciyi etkinleştir",
        "en": "Enable the local file picker",
    },
    "adm.allowed_roots": {"tr": "İzinli veri kökleri", "en": "Allowed data roots"},
    "adm.allowed_roots_help": {
        "tr": "Her satır bir kök yol olmalı.",
        "en": "Each line must be a root path.",
    },
    "adm.apply_runtime": {"tr": "Çalışma zamanına uygula", "en": "Apply at runtime"},
    "adm.rebuild_note": {
        "tr": (
            "Bu işlem etkin servisleri yeniden oluşturur; model değişiklikleri kayıt "
            "uyumluluğunu etkileyebilir."
        ),
        "en": "This rebuilds the active services; model changes can affect record compatibility.",
    },
    "adm.active_config": {"tr": "Etkin yapılandırma", "en": "Active configuration"},
    "adm.advanced_list_hint": {"tr": "virgülle ayırın", "en": "comma-separated"},
    "adm.advanced_validate": {"tr": "Yalnızca doğrula", "en": "Validate only"},
    "adm.advanced_save": {"tr": "Kaydet ve uygula", "en": "Save and apply"},
    "adm.settings_title": {"tr": "Tüm yapılandırma", "en": "Complete configuration"},
    "adm.pinned_title": {"tr": "Sık kullanılan ayarlar", "en": "Frequently used settings"},
    "adm.pinned_help": {
        "tr": (
            "Her gün değişebilen ayarlar en üstte açık durumda. Diğer her ayar kendi "
            "bölümünde, aşağıdadır; burada listelenmek bir ayarı erişilebilir kılmaz, "
            "sadece yerini değiştirir."
        ),
        "en": (
            "The settings that change routinely are open at the top. Every other setting "
            "is below in its own section; appearing here moves a setting, it never makes "
            "one reachable only from here."
        ),
    },
    "adm.sections_title": {"tr": "Bölümler", "en": "Sections"},
    "adm.sections_help": {
        "tr": (
            "Her bölüm yapılandırmanın bir kısmıdır ve sayı, içindeki ayar sayısıdır. "
            "Etiketler her zaman yapılandırma anahtarlarının kendisidir."
        ),
        "en": (
            "Each section is one part of the configuration and the number is how many "
            "settings it holds. Labels are always the configuration keys themselves."
        ),
    },
    "adm.filter_label": {"tr": "Ayar ara", "en": "Find a setting"},
    "adm.filter_help": {
        "tr": "Anahtar adının bir parçası; sunucu sayfayı yeniden çizer.",
        "en": "Part of a key name; the server re-renders the page.",
    },
    "adm.filter_placeholder": {"tr": "ör. faiss", "en": "e.g. faiss"},
    "adm.filter_apply": {"tr": "Ara", "en": "Search"},
    "adm.filter_clear": {"tr": "Filtreyi temizle", "en": "Clear filter"},
    "adm.filter_result": {
        "tr": "{shown}/{total} ayar gösteriliyor.",
        "en": "Showing {shown} of {total} settings.",
    },
    "adm.filter_no_match": {
        "tr": "Bu filtreye uyan ayar yok.",
        "en": "No setting matches this filter.",
    },
    "adm.filter_partial_warning": {
        "tr": (
            "Filtre etkin: sayfada yalnızca eşleşen ayarlar var, bu yüzden tek başına "
            "göndermek yalnızca onları değiştirir. Tümünü değiştirmek için filtreyi "
            "temizleyin."
        ),
        "en": (
            "A filter is active, so the page holds only the matching settings and "
            "submitting on its own changes only those. Clear the filter to change "
            "everything at once."
        ),
    },
    "adm.withheld_title": {
        "tr": "Burada sunulmayan ayarlar",
        "en": "Settings not offered here",
    },
    "adm.withheld_help": {
        "tr": (
            "Bu anahtarlar yapılandırmada durur, böylece kaydedilmiş dosyalar yüklenmeye "
            "devam eder; ancak hiçbir kod yolu onları okumadığı için denetim olarak "
            "gösterilmezler."
        ),
        "en": (
            "These keys stay in the configuration so saved files keep loading, but no "
            "code path reads them, so they are not offered as controls."
        ),
    },
    "adm.advanced_note": {
        "tr": (
            "Uygulama etkin servisleri yeniden oluşturur; model değişiklikleri kayıt "
            "uyumluluğunu etkileyebilir. Kaydet, ayarı .gui-local.json dosyasına yazar ve "
            "bu dosya sonraki açılışta varsayılan yapılandırma olur."
        ),
        "en": (
            "Applying rebuilds the active services; model changes can affect record "
            "compatibility. Save writes .gui-local.json, which the next start reads "
            "instead of config/base.yaml."
        ),
    },
    "adm.group.app": {"tr": "Uygulama", "en": "Application"},
    "adm.group.paths": {"tr": "Dosya yolları", "en": "File paths"},
    "adm.group.audio": {"tr": "Ses işleme", "en": "Audio processing"},
    "adm.group.vad": {"tr": "Konuşma algılama (VAD)", "en": "Voice activity detection (VAD)"},
    "adm.group.diarization": {"tr": "Diarization", "en": "Diarization"},
    "adm.group.embedding": {"tr": "Konuşmacı gömümü", "en": "Speaker embedding"},
    "adm.group.emotion": {"tr": "Akustik duygu analizi", "en": "Acoustic emotion analysis"},
    "adm.group.stt": {"tr": "Konuşmayı metne çevirme", "en": "Speech to text"},
    "adm.group.tts": {"tr": "Metinden konuşma üretme", "en": "Text to speech"},
    "adm.group.search": {"tr": "Arama ve eşleştirme", "en": "Search and matching"},
    "adm.group.identification": {"tr": "Kimlik tanıma kararı", "en": "Identification decision"},
    "adm.group.verification": {"tr": "Doğrulama kararı", "en": "Verification decision"},
    "adm.group.enrollment": {"tr": "Konuşmacı kaydı", "en": "Enrolment"},
    "adm.group.speaker_management": {"tr": "Konuşmacı yönetimi", "en": "Speaker management"},
    "adm.group.benchmark": {"tr": "Benchmark", "en": "Benchmark"},
    "adm.group.api": {"tr": "API ve güvenlik", "en": "API and security"},
    "adm.group.logging": {"tr": "Günlükleme", "en": "Logging"},
    "adm.summary": {"tr": "Özet", "en": "Summary"},
    "adm.database": {"tr": "Veritabanı", "en": "Database"},
    "adm.index": {"tr": "İndeks", "en": "Index"},
    "adm.data_sources": {"tr": "Veri kaynakları", "en": "Data sources"},
    "adm.models_dir": {"tr": "Model dizini", "en": "Model directory"},
    "adm.history": {"tr": "Geçmiş", "en": "History"},
    "adm.benchmark_runs": {"tr": "Benchmark kayıtları", "en": "Benchmark runs"},
    "adm.json_api": {"tr": "JSON API", "en": "JSON API"},
    "adm.col.id": {"tr": "Kimlik", "en": "ID"},
    "adm.col.started": {"tr": "Başlangıç", "en": "Started"},
    "adm.col.duration": {"tr": "Süre", "en": "Duration"},
    "adm.bench_empty.title": {"tr": "Henüz benchmark kaydı yok", "en": "No benchmark run yet"},
    "adm.bench_empty.help": {
        "tr": "Yeni bir benchmark koşumu başlatın.",
        "en": "Start a new benchmark run.",
    },
    "adm.new_run": {"tr": "Yeni koşum", "en": "New run"},
    "adm.bench.start_title": {"tr": "Benchmark başlat", "en": "Start a benchmark"},
    "adm.bench.settings": {"tr": "Ayarlar", "en": "Settings"},
    "adm.bench.dataset": {"tr": "Veri seti", "en": "Dataset"},
    "adm.bench.builtin_smoke": {
        "tr": "Hazır duman testi (dahili veri)",
        "en": "Built-in smoke test (synthetic data)",
    },
    "adm.bench.rows": {"tr": "kayıt", "en": "rows"},
    "adm.bench.not_ready": {"tr": "hazır değil", "en": "not ready"},
    "adm.bench.threshold": {"tr": "Benzerlik eşiği", "en": "Similarity threshold"},
    "adm.bench.margin": {"tr": "Top-1/Top-2 farkı", "en": "Top-1/Top-2 margin"},
    "adm.bench.start": {"tr": "Başlat", "en": "Start"},
    "adm.bench.scope": {"tr": "Kapsam", "en": "Scope"},
    "adm.bench.mode_full": {"tr": "Tam koşum", "en": "Full run"},
    "adm.bench.mode_full_help": {
        "tr": "Veri setindeki her kayıt",
        "en": "Every record in the dataset",
    },
    "adm.bench.mode_sample": {"tr": "Filtreli örneklem", "en": "Filtered sample"},
    "adm.bench.mode_sample_help": {
        "tr": "Önce filtrele, kalanlar arasından örnekle",
        "en": "Filter first, then sample from what remains",
    },
    "adm.bench.min_duration": {"tr": "Asgari süre (sn)", "en": "Minimum duration (s)"},
    "adm.bench.max_duration": {"tr": "Azami süre (sn)", "en": "Maximum duration (s)"},
    "adm.bench.min_size": {"tr": "Asgari dosya boyutu (bayt)", "en": "Minimum file size (bytes)"},
    "adm.bench.limit_kind": {"tr": "Sınır türü", "en": "Limit type"},
    "adm.bench.limit_per_speaker": {"tr": "Konuşmacı başına dosya", "en": "Files per speaker"},
    "adm.bench.limit_max_files": {"tr": "Toplam azami dosya", "en": "Max total files"},
    "adm.bench.limit_max_duration": {
        "tr": "Toplam azami süre (sn)",
        "en": "Max total duration (s)",
    },
    "adm.bench.limit_value": {"tr": "Sınır değeri", "en": "Limit"},
    "adm.bench.strategy": {"tr": "Örnek seçimi", "en": "Sample selection"},
    "adm.bench.strategy_longest": {"tr": "En uzunlar", "en": "Longest"},
    "adm.bench.strategy_median": {"tr": "Ortanca uzunluklar", "en": "Median length"},
    "adm.bench.strategy_alphabetical": {"tr": "Ada göre ilk N", "en": "Alphabetical first N"},
    "adm.bench.trashed": {"tr": "Çöp", "en": "Trash"},
    "adm.bench.trashed_title": {
        "tr": "Silinen benchmark kayıtları",
        "en": "Deleted benchmark runs",
    },
    "adm.diagnostics": {"tr": "Tanılama", "en": "Diagnostics"},
    "adm.ready": {"tr": "Hazır", "en": "Ready"},
    "adm.not_ready": {"tr": "Hazır değil", "en": "Not ready"},
    "adm.service_failed": {
        "tr": "Servis başlatılamadı veya hazırlık kontrolü başarısız oldu.",
        "en": "The service could not start, or the readiness check failed.",
    },
    "adm.app": {"tr": "Uygulama", "en": "Application"},
    "adm.source_warning": {"tr": "Veri kaynağı uyarısı", "en": "Data source warning"},
    "adm.none": {"tr": "Yok", "en": "None"},
    "adm.api_auth": {"tr": "API kimlik doğrulaması", "en": "API authentication"},
    "adm.api_auth_value": {
        "tr": "Tarayıcı oturumu sonraki aşamada",
        "en": "Browser session comes in a later phase",
    },

    # --- benchmark run detail ----------------------------------------------
    "common.on": {"tr": "Açık", "en": "On"},
    "common.off": {"tr": "Kapalı", "en": "Off"},
    "bench.eyebrow": {"tr": "Benchmark koşum detayı", "en": "Benchmark run detail"},
    "bench.title": {"tr": "Koşum detayı", "en": "Run detail"},
    "bench.back": {"tr": "Benchmark geçmişine dön", "en": "Back to benchmark history"},
    "bench.scores_category": {"tr": "Performans metrikleri", "en": "Performance metrics"},
    "bench.scores": {"tr": "Sonuç skorları", "en": "Result scores"},
    "bench.score": {"tr": "Başarı", "en": "Score"},
    "bench.top1": {"tr": "Top-1 başarısı", "en": "Top-1 accuracy"},
    "bench.recall": {"tr": "Bilinen hatırlama", "en": "Known recall"},
    "bench.rejection": {"tr": "Bilinmeyen reddi", "en": "Unknown rejection"},
    "bench.false_id": {"tr": "Yanlış tanıma oranı", "en": "False identification rate"},
    "bench.rows": {"tr": "Kayıt satırı", "en": "Manifest rows"},
    "bench.known_rows": {"tr": "bilinen", "en": "known"},
    "bench.unknown_rows": {"tr": "bilinmeyen", "en": "unknown"},
    "bench.errors": {"tr": "İşleme hataları", "en": "Processing errors"},
    "bench.latency": {"tr": "Gecikme (p50/p95/p99)", "en": "Latency (p50/p95/p99)"},
    "bench.rtf": {"tr": "Gerçek zaman çarpanı (RTF)", "en": "Real-time factor (RTF)"},
    "bench.fps": {"tr": "Dosya/sn", "en": "Files per second"},
    "bench.similarity": {"tr": "Benzerlik (min/ort/maks)", "en": "Similarity (min/mean/max)"},
    "bench.threshold_blocked": {"tr": "Eşik altında kalan", "en": "Blocked by threshold"},
    "bench.reasons": {"tr": "Karar gerekçeleri", "en": "Decision reasons"},
    "bench.settings_category": {"tr": "Yapılandırma", "en": "Configuration"},
    "bench.settings_title": {"tr": "Koşum ayarları", "en": "Run settings"},
    "bench.set.sample_rate": {"tr": "Örnekleme hızı (Hz)", "en": "Sample rate (Hz)"},
    "bench.set.warmup": {"tr": "Isınma koşusu", "en": "Warm-up runs"},
    "bench.full_config": {
        "tr": "Bu koşunun tam yapılandırması",
        "en": "This run's full configuration",
    },
    "bench.scope_category": {"tr": "Değerlendirme kümesi", "en": "Evaluation set"},
    "bench.scope": {"tr": "Veri kapsamı", "en": "Data scope"},
    "bench.test_dataset": {"tr": "Sınama veri seti", "en": "Test dataset"},
    "bench.enrollment_dataset": {"tr": "Kayıt veri seti", "en": "Enrollment dataset"},
    "bench.dataset_missing": {
        "tr": "(kayıt manifesti kullanılmadı)",
        "en": "(no enrollment manifest)",
    },
    "bench.coverage": {"tr": "Katalog kapsamı", "en": "Catalog coverage"},
    "bench.missing_count": {"tr": "Katalogda eksik", "en": "Missing from catalog"},
    "bench.per_speaker_category": {"tr": "Detaylı döküm", "en": "Detailed breakdown"},
    "bench.per_speaker": {"tr": "Konuşmacı bazlı sonuçlar", "en": "Per-speaker results"},
    "bench.no_per_speaker": {
        "tr": "Bu koşumda konuşmacı bazlı sonuç üretilmedi.",
        "en": "No per-speaker result was produced in this run.",
    },
    "bench.confusions_category": {"tr": "Hata analizi", "en": "Error analysis"},
    "bench.confusions": {"tr": "En sık karışanlar", "en": "Top confusions"},
    "bench.failed_category": {"tr": "Ayrık durumlar", "en": "Diagnostics"},
    "bench.failed": {"tr": "Okunamayan dosyalar", "en": "Failed files"},
    "bench.no_failed": {"tr": "Okunamayan dosya yok.", "en": "No failed files."},
    "bench.raw_record": {"tr": "Ham koşum raporu", "en": "Raw run report"},
    "bench.col.model": {"tr": "Model", "en": "Model"},
    "bench.col.scale": {"tr": "Ölçek (dosya)", "en": "Scale (files)"},
    "bench.col.attempts": {"tr": "Deneme", "en": "Attempts"},
    "bench.col.correct": {"tr": "Doğru", "en": "Correct"},
    "bench.col.unknown_returned": {"tr": "Bilinmiyor dönen", "en": "Returned unknown"},
    "bench.col.avg_similarity": {"tr": "Ort. benzerlik", "en": "Avg similarity"},
    "bench.col.expected": {"tr": "Beklenen", "en": "Expected"},
    "bench.col.returned": {"tr": "Dönen", "en": "Returned"},
    "bench.col.count": {"tr": "Sayı", "en": "Count"},
    "bench.col.p50": {"tr": "p50", "en": "p50"},

    # --- server-side notices and errors -------------------------------------
    # These are produced in the router, not a template, so they are looked up
    # with the same catalogue rather than left as Turkish literals.
    "notice.source_added": {"tr": "Veri kaynağı eklendi.", "en": "Data source added."},
    "notice.source_updated": {"tr": "Veri kaynağı güncellendi.", "en": "Data source updated."},
    "notice.source_deleted": {"tr": "Veri kaynağı kaldırıldı.", "en": "Data source removed."},
    "notice.import_imported": {
        "tr": "Dosya içe aktarıldı ve İçe aktarılan dosyalar kaynağına eklendi.",
        "en": "The file was imported into the imports source.",
    },
    "notice.speaker_updated": {"tr": "Konuşmacı güncellendi.", "en": "Speaker updated."},
    "notice.speaker_deleted": {"tr": "Konuşmacı silindi.", "en": "Speaker deleted."},
    "notice.speaker_restored": {"tr": "Konuşmacı geri alındı.", "en": "Speaker restored."},
    "notice.speaker_purged": {
        "tr": "Konuşmacı ve tüm verileri kalıcı olarak silindi.",
        "en": "The speaker and every stored trace of it were purged.",
    },
    "notice.speakers_merged": {"tr": "Konuşmacılar birleştirildi.", "en": "Speakers merged."},
    "notice.enroll_queued": {
        "tr": "Kayıt işi başlatıldı; ilerleme ve sonuç aşağıda görünür.",
        "en": "The registration job has started; progress and result appear below.",
    },
    "notice.filters_saved": {
        "tr": "Kayıt filtreleri kaydedildi.",
        "en": "Record filters saved.",
    },
    "notice.filters_reset": {
        "tr": "Kaynak genel ses ayarını izliyor.",
        "en": "The source follows the global audio configuration.",
    },
    "notice.analysis_queued": {
        "tr": "Analiz işi başlatıldı; ilerlemeyi İşler sayfasından izleyebilirsiniz.",
        "en": "The analysis job has started; track it on the Jobs page.",
    },
    "notice.job_started": {
        "tr": "İş başlatıldı; ilerleme aşağıda otomatik güncellenir.",
        "en": "The job has started; the progress below updates itself.",
    },
    "notice.advanced_validated": {
        "tr": (
            "Ayarlar geçerli; uygulansa {changed} anahtar değişirdi. "
            "Çalışma zamanı değiştirilmedi."
        ),
        "en": (
            "The settings are valid; applying them would change {changed} keys. "
            "The running service is unchanged."
        ),
    },
    "notice.advanced_applied": {
        "tr": "Ayarlar çalışma zamanına uygulandı; {changed} anahtar değişti.",
        "en": "The settings were applied at runtime; {changed} keys changed.",
    },
    "notice.advanced_saved": {
        "tr": (
            "Ayarlar uygulandı ve .gui-local.json dosyasına kaydedildi; "
            "{changed} anahtar değişti."
        ),
        "en": (
            "The settings were applied and saved to .gui-local.json; "
            "{changed} keys changed."
        ),
    },
    "notice.benchmark_deleted": {"tr": "Benchmark kaydı silindi.", "en": "Benchmark run deleted."},
    "notice.benchmark_queued": {
        "tr": "Benchmark koşumu başlatıldı.",
        "en": "Benchmark run started.",
    },
    "notice.benchmark_restored": {
        "tr": "Benchmark kaydı geri alındı.",
        "en": "Benchmark run restored.",
    },

    "error.pick_a_duplicate_match": {
        "tr": "Birleştirmek için en az bir eşleşme işaretleyin.",
        "en": "Tick at least one match to merge.",
    },
    "error.duplicates_disabled": {
        "tr": "Yinelenen denetimi devre dışı; yinelenen denetimi yapılandırmada etkinleştirin.",
        "en": "Duplicate detection is disabled; enable it in the configuration.",
    },
    "error.pick_operation_and_speakers": {
        "tr": "Geçerli bir işlem ve en az bir konuşmacı seçin.",
        "en": "Choose a valid operation and at least one speaker.",
    },
    "error.unknown_speaker": {
        "tr": "Bilinmeyen konuşmacı: {names}",
        "en": "Unknown speaker: {names}",
    },
    "error.benchmark_not_found": {
        "tr": "Benchmark kaydı bulunamadı.",
        "en": "Benchmark run was not found.",
    },
    "error.pick_benchmark_dataset": {
        "tr": "Bir veri seti seçin.",
        "en": "Choose a dataset.",
    },
    "error.unknown_settings_action": {
        "tr": "Bilinmeyen ayar işlemi.",
        "en": "Unknown settings action.",
    },
    "error.pick_a_source": {"tr": "Bir veri kaynağı seçin.", "en": "Choose a data source."},
    "error.enroll_unsupported": {
        "tr": "Bu kaynak türünde kayıt başlatılamaz.",
        "en": "Registration cannot start for this source type.",
    },
    "error.filters_invalid": {
        "tr": "Filtre alanlarına geçerli sayısal değerler girin.",
        "en": "Enter valid numeric values in the filter fields.",
    },
    "error.pick_source_and_file": {
        "tr": "Kaynak ve ses dosyası seçin.",
        "en": "Choose a source and an audio file.",
    },
    "error.analyze_unsupported": {
        "tr": "Bu kaynak türünde analiz başlatılamaz.",
        "en": "Analysis cannot start for this source type.",
    },
    "error.verify_needs_speaker": {
        "tr": "Doğrulama için konuşmacı seçmelisiniz.",
        "en": "Choose a speaker for verification.",
    },
    "error.verify_unknown_speaker": {
        "tr": "Seçilen konuşmacı artık kayıtlı değil.",
        "en": "The chosen speaker is no longer enrolled.",
    },
    "error.job_busy_generic": {
        "tr": "Sistem şu anda başka bir ağır iş çalıştırıyor. Bitince yeniden deneyin.",
        "en": "The system is running another heavy job. Try again when it finishes.",
    },
    "error.job_busy_detail": {
        "tr": "Katalog yazıcı slotu şu anda dolu: {kind}{detail} çalışıyor. "
        "Bu iş tamamlanınca yeniden deneyin; ilerlemeyi İşler sayfasından izleyebilirsiniz.",
        "en": "The catalog-writer slot is busy: {kind}{detail} is running. "
        "Try again once it finishes; you can track it on the Jobs page.",
    },
    "error.job_limit_detail": {
        "tr": "Eşzamanlı kısa iş sınırına ulaşıldı. Bir iş bitince yeniden deneyin.",
        "en": "The concurrent one-shot job limit is reached. Try again once a job finishes.",
    },
    "jobkind.analyze": {"tr": "analiz", "en": "analysis"},
    "jobkind.enroll": {"tr": "toplu kayıt", "en": "bulk registration"},
    "jobkind.other": {"tr": "ağır iş", "en": "heavy job"},
    "jobkind.benchmark": {"tr": "benchmark", "en": "benchmark"},

    # --- workspace ---------------------------------------------------------
    "ws.eyebrow": {"tr": "Operatör çalışma alanı", "en": "Operator workspace"},
    "ws.title": {"tr": "Ses kaynağından sonuca", "en": "From audio source to result"},
    "ws.lede": {
        "tr": "Kaynağı hazırlayın, konuşmacıları kaydedin veya mevcut katalogla analiz yapın.",
        "en": "Prepare a source, register speakers, or analyse against the existing catalog.",
    },
    "ws.choose_source": {"tr": "Kaynak seç", "en": "Choose a source"},
    "ws.enroll_now": {"tr": "Kayıt yap", "en": "Register"},
    "ws.flow_label": {"tr": "Ana iş akışı", "en": "Primary workflow"},
    "ws.step1": {"tr": "Kaynak", "en": "Source"},
    "ws.step1_help": {"tr": "Ses dosyalarını hazırlayın", "en": "Prepare the audio files"},
    "ws.step2": {"tr": "Kayıt", "en": "Registration"},
    "ws.step2_help": {"tr": "Konuşmacı profilini oluşturun", "en": "Create a speaker profile"},
    "ws.step3": {"tr": "Analiz", "en": "Analysis"},
    "ws.step3_help": {
        "tr": "Sonucu inceleyin ve dışa aktarın",
        "en": "Review the result and export it",
    },
    "ws.current_task": {"tr": "Devam eden görev", "en": "Current task"},
    "ws.pick_source": {"tr": "Bir kaynak seçin", "en": "Choose a source"},
    "ws.change": {"tr": "Değiştir", "en": "Change"},
    "ws.stat_type": {"tr": "Tür", "en": "Type"},
    "ws.stat_files": {"tr": "Ses dosyası", "en": "Audio files"},
    "ws.stat_speakers": {"tr": "Konuşmacı", "en": "Speakers"},
    "ws.stat_duration": {"tr": "Toplam süre", "en": "Total duration"},
    "ws.enroll_from": {"tr": "Bu kaynaktan kayıt yap", "en": "Register from this source"},
    "ws.analyze_this": {"tr": "Bu kaynağı analiz et", "en": "Analyse this source"},
    "ws.pick_source_help": {
        "tr": "Kayıt ve analiz sayfalarında kullanılacak veri kaynağını buradan seçin.",
        "en": "Choose here the data source to use on the registration and analysis pages.",
    },
    "ws.open_sources": {"tr": "Kaynakları aç", "en": "Open sources"},
    "ws.ready.label": {"tr": "Hazırlık durumu", "en": "Readiness"},
    "ws.ready.sources": {
        "tr": "Kaynak: {ready}/{total} hazır",
        "en": "Sources: {ready}/{total} ready",
    },
    "ws.ready.coverage": {
        "tr": "Katalog: {covered}/{total} konuşmacı",
        "en": "Catalog: {covered}/{total} speakers",
    },
    "ws.ready.coverage_empty": {
        "tr": "Katalog: henüz konuşmacı yok",
        "en": "Catalog: no speakers yet",
    },
    "ws.ready.coverage_unavailable": {
        "tr": "Katalog: okunamadı",
        "en": "Catalog: unavailable",
    },
    "ws.recent.eyebrow": {"tr": "Son sonuç", "en": "Recent result"},
    "ws.recent.empty_title": {"tr": "Sonuç bekleniyor", "en": "No result yet"},
    "ws.recent.empty": {
        "tr": "Tamamlanmış bir sonuç yok; bir kayıt veya analiz "
        "başlattığınızda burada görünür.",
        "en": "No completed result yet; a registration or analysis appears here.",
    },
    "ws.recent.open": {"tr": "İşi aç", "en": "Open job"},
    "ws.recent.jobs": {"tr": "İşlere git", "en": "Go to Jobs"},

    # --- job strip ---------------------------------------------------------
    "strip.idle": {"tr": "Hazır", "en": "Ready"},
    "strip.job_details": {"tr": "İş ayrıntıları", "en": "Job details"},
    "strip.slot_note": {"tr": "eşzamanlı iş", "en": "concurrent jobs"},
    "strip.slot_hint": {
        "tr": "Aynı anda bir uzun iş (benchmark / toplu kayıt) ve sınırlı sayıda kısa iş "
        "çalışabilir; ayrıntılar İşler sayfasında.",
        "en": "One long job (benchmark / bulk enrollment) and a bounded number of one-shot "
        "jobs may run at once; details on the Jobs page.",
    },
    "strip.active_count": {"tr": "{count} iş", "en": "{count} jobs"},
    "strip.job": {"tr": "İş", "en": "Job"},
    "strip.running": {"tr": "Çalışıyor", "en": "Running"},

    # --- shared job card ---------------------------------------------------
    "job.progress": {"tr": "İş ilerlemesi", "en": "Job progress"},
    "job.pause": {"tr": "Duraklat", "en": "Pause"},
    "job.resume": {"tr": "Devam et", "en": "Resume"},
    "job.stop": {"tr": "Durdur", "en": "Stop"},
    "job.no_result": {
        "tr": "Bu iş için kaydedilmiş bir sonuç yok.",
        "en": "No stored result for this job.",
    },
    "job.working": {
        "tr": "İş arka planda çalışıyor; bu kart otomatik güncellenir.",
        "en": "The job runs in the background; this card updates itself.",
    },
    "job.refresh": {"tr": "Durumu yenile", "en": "Refresh status"},
    "job.listen_current": {
        "tr": "İşlenen kaydı dinle:",
        "en": "Listen to the recording being processed:",
    },
    "job.raw_result": {"tr": "İş sonucu", "en": "Job result"},
    "job.enrolled_speakers": {
        "tr": "Kaydedilen konuşmacılar",
        "en": "Enrolled speakers",
    },
    "job.enrolled_note": {"tr": "Not", "en": "Note"},
    "job.skipped_count": {"tr": "kayıt atlandı", "en": "skipped"},
    "job.csv": {"tr": "CSV indir", "en": "Download CSV"},
    "job.config": {"tr": "Çalıştırma yapılandırması", "en": "Run configuration"},
    "job.rerun": {"tr": "Yeniden çalıştır", "en": "Run again"},
    "job.edit_run": {"tr": "Düzenle ve çalıştır", "en": "Edit and run"},
    "edit.banner": {
        "tr": "Form, şu işin kayıtlı yapılandırmasıyla önceden dolduruldu:",
        "en": "This form is prefilled from the saved configuration of job:",
    },
    "edit.start_fresh": {"tr": "Boş form ile devam et", "en": "Start with a fresh form"},

    # --- result summary (below the progress bar) ---------------------------
    "result.summary": {"tr": "İş özeti", "en": "Job summary"},
    "result.summary.files": {"tr": "Aday kayıt", "en": "Candidate records"},
    "result.summary.new_speakers": {
        "tr": "yeni konuşmacı",
        "en": "new speakers",
    },
    "result.summary.updated_speakers": {
        "tr": "mevcut kataloğa eklendi",
        "en": "added to the existing catalog",
    },
    "result.summary.skipped": {"tr": "atlandı", "en": "skipped"},
    "result.summary.speakers": {"tr": "konuşmacı", "en": "speakers"},
    "result.summary.matched": {"tr": "eşleşti", "en": "matched"},
    "result.summary.unknown": {"tr": "bilinmiyor", "en": "unknown"},

    # --- result card: media, speakers, match -------------------------------
    "result.waveform": {"tr": "Ses dalgası", "en": "Waveform"},
    "result.audio_unsupported": {
        "tr": "Tarayıcınız ses oynatmayı desteklemiyor.",
        "en": "Your browser cannot play audio.",
    },
    "result.speaker_timeline": {"tr": "Konuşmacı zaman çizelgesi", "en": "Speaker timeline"},
    "result.scores": {"tr": "Eşleşme skorları", "en": "Match scores"},
    "result.match_table_caption": {"tr": "Eşleşme sonuçları", "en": "Match results"},
    "result.col.speaker": {"tr": "Konuşmacı", "en": "Speaker"},
    "result.col.metric": {"tr": "Metrik", "en": "Metric"},
    "result.col.decision": {"tr": "Karar", "en": "Decision"},
    "result.col.similarity": {"tr": "Benzerlik", "en": "Similarity"},
    "result.col.candidate": {"tr": "Aday", "en": "Candidate"},
    "result.col.duration": {"tr": "Süre", "en": "Duration"},
    "result.col.score": {"tr": "Skor", "en": "Score"},
    "result.play_speaker": {"tr": "Konuşmacıyı dinle", "en": "Listen to speaker"},
    "result.play_candidate": {"tr": "Adayı dinle", "en": "Listen to candidate"},
    "result.play": {"tr": "Dinle", "en": "Listen"},
    "result.pause": {"tr": "Duraklat", "en": "Pause"},
    "result.gauge.raw": {
        "tr": "ham benzerlik · olasılık değildir",
        "en": "raw similarity · not a probability",
    },
    "result.gauge.metric": {"tr": "metrik", "en": "metric"},
    "result.gauge.threshold": {"tr": "eşik", "en": "threshold"},

    # --- result card: emotion ---------------------------------------------
    "result.emotion": {"tr": "Duygu analizi", "en": "Emotion analysis"},
    "result.emotion.none": {
        "tr": "Bu kayıtta duygu penceresi üretilmedi.",
        "en": "No emotion window was produced for this recording.",
    },
    "result.sentiment_timeline": {"tr": "Duygu zaman çizelgesi", "en": "Sentiment timeline"},

    # --- result card: transcript ------------------------------------------
    "result.transcript": {"tr": "Konuşma metni", "en": "Transcript"},
    "result.transcript.none": {
        "tr": "Zaman damgalı metin segmenti üretilmedi.",
        "en": "No timestamped text segment was produced.",
    },
    "result.transcript.hint": {
        "tr": "Bir satıra tıklayın; ses oynatıcı o anda atlar.",
        "en": "Click a line; the player jumps to that moment.",
    },
    "result.transcript.jump_title": {
        "tr": "buraya git",
        "en": "jump here",
    },

    # --- text to speech ---------------------------------------------------
    "tts.eyebrow": {"tr": "Konuşma üretimi", "en": "Speech synthesis"},
    "tts.title": {"tr": "Metinden konuşma", "en": "Text to speech"},
    "tts.lede": {
        "tr": (
            "Türkçe metni Antalia-2 Mini ile yapay bir sese dönüştürün. "
            "Üretilen ses insan kaydı değildir."
        ),
        "en": (
            "Turn Turkish text into a synthetic voice with Antalia-2 Mini. "
            "The output is not a human recording."
        ),
    },
    "tts.disabled.title": {"tr": "Konuşma üretimi kapalı", "en": "Speech synthesis is off"},
    "tts.disabled.help": {
        "tr": "Etkinleştirmek için tts.enabled ayarını açın ve tts ekini kurun.",
        "en": "Turn on tts.enabled and install the tts extra to use it.",
    },
    "tts.form.label": {"tr": "Seslendirilecek metin", "en": "Text to synthesize"},
    "tts.form.help": {
        "tr": "Yalnızca Türkçe; tek, yapay bir erkek ses. Kopyalama veya taklit yok.",
        "en": "Turkish only; one synthetic male voice. No cloning or impersonation.",
    },
    "tts.form.submit": {"tr": "Seslendir", "en": "Synthesize"},
    "tts.form.busy": {
        "tr": "Üretiliyor… model ilk kullanımda yüklenir",
        "en": "Synthesizing… the model loads on first use",
    },
    "tts.count": {"tr": "{count} / {max}", "en": "{count} / {max}"},
    "tts.result.synthetic": {
        "tr": "Yapay üretilmiş ses — insan kaydı değildir. Dinleyicilere açıklayın.",
        "en": "Synthetic speech — not a human recording. Disclose it to listeners.",
    },
    "tts.result.model": {"tr": "Model", "en": "Model"},
    "tts.result.duration": {"tr": "Süre", "en": "Duration"},
    "tts.result.sample_rate": {"tr": "Örnekleme hızı", "en": "Sample rate"},
    "tts.result.processing": {"tr": "İşlem süresi", "en": "Processing time"},
    "tts.result.artifact": {"tr": "Çıktı dosyası", "en": "Artifact"},
    "tts.result.attribution": {
        "tr": "Ses: {name} · {author} · {source} · Apache-2.0",
        "en": "Voice: {name} · {author} · {source} · Apache-2.0",
    },
    "tts.error.disabled": {"tr": "Konuşma üretimi kapalı.", "en": "Speech synthesis is disabled."},
}
# fmt: on


def normalise_locale(value: Any) -> str:
    """Return a supported locale code, or the default."""
    text = str(value or "").strip().lower().replace("_", "-")
    if not text:
        return DEFAULT_LOCALE
    primary = text.split("-", 1)[0]
    return primary if primary in LOCALES else DEFAULT_LOCALE


def _accept_language_locale(header: str) -> str | None:
    """Pick the first supported locale from an Accept-Language header."""
    for chunk in str(header or "").split(","):
        tag = chunk.split(";", 1)[0].strip().lower().replace("_", "-")
        primary = tag.split("-", 1)[0]
        if primary in LOCALES:
            return primary
    return None


def resolve_locale(cookie_value: Any = None, accept_language: str = "") -> str:
    """Resolve the locale: explicit cookie first, then Accept-Language, then default."""
    if cookie_value:
        candidate = str(cookie_value).strip()
        primary = candidate.split("-", 1)[0].lower()
        if primary in LOCALES:
            return primary
    from_header = _accept_language_locale(accept_language)
    return from_header or DEFAULT_LOCALE


def translate(key: str, locale: str = DEFAULT_LOCALE, **params: Any) -> str:
    """Look up a key, falling back to Turkish and then to the key itself.

    Never raises and never returns an empty string, so a missing translation
    degrades to readable Turkish instead of a raw key.
    """
    entry = CATALOG.get(key)
    if entry is None:
        return key
    text = entry.get(locale) or entry.get(DEFAULT_LOCALE) or key
    if params:
        return text.format(**params)
    return text


def translator(locale: str) -> Any:
    """Return a single-argument callable bound to `locale` for template use."""

    def _t(key: str, **params: Any) -> str:
        return translate(key, locale, **params)

    return _t


def js_strings(locale: str) -> dict[str, str]:
    """Translated strings for `app.js`, as a flat `{key: text}` mapping."""
    return {key: translate(key, locale) for key in CATALOG}
