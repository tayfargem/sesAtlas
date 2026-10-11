# SesAtlas Frontend Analiz ve İyileştirme Planı

Bu plan, SesAtlas web arayüzünün (FastAPI + Jinja2 + HTMX + Vanilla JS/CSS) kapsamlı teknik analizini, temizlik adımlarını, mantık/state bug düzeltmelerini ve UI/UX revizyonlarını içerir.

---

## 1. Mimari Genel Bakış

- **Sunucu Katmanı:** `src/sa_app/api/routers/ui.py` (FastAPI route'ları, SSR HTML ve partial yanıtları).
- **Şablonlar:** `src/sa_app/ui/templates/` (12 tam sayfa, 13 partial Jinja2 şablonu).
- **İstemci Betiği:** `src/sa_app/ui/static/app.js` (Web Audio API, EventSource SSE, HTMX olay bağlamaları, tema geçişleri).
- **Stil Dosyası:** `src/sa_app/ui/static/app.css` (Pico CSS üzerine özel tasarım token'ları, duyarlı düzen, koyu tema kuralları).

---

## 2. Fazlar ve Uygulama Adımları

### Faz 1: Atıl Kod ve Yetim Öğelerin Temizliği
- **Kullanılmayan CSS:** `app.css` içerisindeki atıl seçiciler (`.placeholder-card`, `.benchmark-detail-card`) temizlenecek.
- **Etkisiz Nitelikler:** HTMX isteği yapmayan standart POST formlarında yer alan etkisiz `hx-confirm` nitelikleri (`catalog.html`, `speaker.html`, `catalog_speakers.html`) temizlenecek; güvenli onay native `onsubmit`/`onclick` ile sağlanmaya devam edecek.
- **Legacy Rotalar:** `test_ui_retirement.py` tarafından denetlenen 13 adet geriye dönük uyumluluk yönlendirmesi korunacak.

### Faz 2: Mantıksal ve Fonksiyonel İyileştirmeler (Logic & State)
- **Çift Onay Çakışması:** `source_row.html` üzerindeki HTMX destekli kaynak silme formunda hem `hx-confirm` hem de native `onsubmit` bulunmasından kaynaklanan çift onay penceresi riski düzeltilecek.
- **Hata Yönetimi (Audio Playback):** `app.js` içerisindeki `audio.play().catch(...)` çağrılarında sessizce yutulan oynatma hataları yakalanıp konsola/kullanıcıya bağlamsal hata geribildirimi sunulacak.
- **Form Validasyonu ve Uç Durumlar:** Numerik filtreler ve arama kutularında form kontrolleri (`min`, `max`, `step`, `required`) pekiştirilecek.

### Faz 3: UI/UX, İkiz Başlıklar ve Tasarım Tutarlılığı (CSS / Typography)
- **İkiz Başlıkların Ayrıştırılması (Seçenek B):** `benchmark_run.html`, `catalog.html`, `speaker.html` sayfalarında `eyebrow` ve `h2` etiketlerinin birebir aynı i18n metnini tekrarlaması sorunu giderilecek. `i18n.py` içerisine bağlamsal üst kategori başlıkları (EN + TR) eklenerek hiyerarşi netleştirilecek.
- **Tasarım Token'ları & Koyu Tema:** `.status-*` ve `.issue-*` sınıfları için CSS değişkenleri (`--status-completed-bg`, vb.) tanımlanacak, açık ve koyu tema için kontrast standartlarına uygun hale getirilecek.
- **Taşma ve Metin Koruması:** `.badge`, `.status`, `.job-slot-note`, `.side-nav a` gibi dar alan bileşenlerine `max-width`, `overflow: hidden`, `text-overflow: ellipsis` koruması eklenecek.
- **Tipografi ve Spacing:** `11px` ve `17px` gibi rem ölçeği dışındaki font boyutları standardize edilecek, çip padding'leri uyumlu hale getirilecek.
