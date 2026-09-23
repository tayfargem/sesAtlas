# Uzman genel incelemesi — uygulama özeti

Tarih: 2026-08-23 (0.5.1 anlık görüntüsü). Bulgular güncel kod üzerinde doğrulanmıştır.
Tamamlanan maddeler aşağıda kısa tutulur; açık kalan işlerin güncel tek kaynağı
[../known-limitations.md](../known-limitations.md).

## Tamamlanan bulgular

- **B1 — Paketleme:** Kaynak standart `src/speaker_recognition/` düzenine döndü; Hatch hedefi
  `packages = ["src/speaker_recognition"]`. Editable kurulum çalışma ağacını gösterir.
- **B2 — pytest temp:** `addopts = "-ra --basetemp=.pytest-tmp"` ve `.gitignore` girdisi eklendi.
  Kullanıcı TEMP ACL onarımı repo dışı bir sistem işi olarak bırakıldı.
- **B3 — Kalite kapıları:** Deterministik API/pipeline/benchmark/faiss testleri `make test`
  kapsamına alındı; gerçek model testleri integration kademesinde kaldı.
- **B4 — Duck-typing hack:** `except TypeError` imza fallback'leri kaldırıldı; fake'ler
  `metric=None` sözleşmesine uyduruldu.
- **B5 — `/ready` kapsülleme:** VAD, diarizer ve emotion tabanlarına public no-op `warm_up()`
  eklendi; `/ready` yalnız bu sözleşmeyi çağırır.
- **B7 — Doküman çelişkileri:** STT'nin var olduğu ve varsayılan kapalı olduğu architecture ve
  README'de tutarlı hale getirildi; PR şablonu komutları düzeltildi.
- **B9 (kısmi):** `tests/conftest.py` mutlak `Path(__file__)` tabanlı; model manifest hash'i
  `.cache`, `__pycache__`, `.pyc`, `.pyo` dışlıyor.

## Açık kalan bulgular

- **B6 — Güvenlik:** auth/CORS/rate limit yok, Docker `0.0.0.0`, `allow_local_file_dialog`
  varsayılanı. Bkz. known-limitations "Güvenlik ve veri yönetişimi".
- **B8 — Repo hijyeni:** `docs/assets/mermaid-diagram.svg` referanssız; geçmiş commit'ler
  yeniden yazılmadı (hook sonraki commit'lerde kuralı uygular).
- **B9 — Kalan kokular:** `api/app.py` router ayrıştırması yapılmadı; `audioop` bağımlılığı;
  sağlayıcı listelerinin üç yerde kopyası. Bkz. known-limitations.
