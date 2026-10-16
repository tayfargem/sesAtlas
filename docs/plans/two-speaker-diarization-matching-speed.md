# 2. Konuşmacı Tespiti, Benzerlik Tutarlılığı ve Hız – Uygulama Planı

## Amaç

Call-center profilinde (`config/application-callcenter.yaml`: mono downmix + diarization) bir kayıtta 2 konuşmacı varken 2. konuşmacı bazen bulunamıyor veya yanlış eşleşiyor. Hedefler:

1. 2. konuşmacının bulunma oranını ölçülebilir şekilde en üst düzeye çıkarmak.
2. Benzerlik skorlarını/kararlarını (MATCH / UNKNOWN) tutarlı, tekrarlanabilir ve kalibre hale getirmek.
3. Aynı doğrulukta uçtan uca süreyi belirgin biçimde düşürmek.

> [!IMPORTANT]
> **Durum (2026-10-16, 0.103.x):** Faz 0–3 ve Faz 4'ün C2/C3/C5 maddeleri uygulandı —
> ölçüm düzeneği (`0.98.0`), çoklu-konuşmacı rafinasyonu + S-norm kohort normalizasyonu +
> toplu sorgu gömmesi (`0.99.0`), aday rerank matrisi ve diarization kesişimi optimizasyonları
> (`0.98.1`). A3'ün zorlamalı 2-küme yeniden koşusu yeniden tasarlandı: yeniden kümeleme
> yalnızca tespit edilen sayı `max_speakers`'ı aşarsa yapılır ve küme birleştirme/ayrma
> kararı gömme doğrulamasıyla (`sa_core/diarization/refine.py`) verilir. Kalan açık
> maddeler: C4 aşama önbelleği, C6 Simhash anahtar iyileştirmesi (kısmen: önbellek artık
> örnek-kapsamlı ve sınırlı) ve Faz 3 ablasyon kararları (hybrid ağırlıkları, varsayılan
> gömme modeli) — bunlar `docs/plans/TODO.md` "Matching quality" bölümünde izlenir.
> "Ölçmeden tuning yok" kuralı geçerliliğini korur.

## Mevcut hat (özet)

```mermaid
flowchart LR
  A[load_audio] --> B["preprocess: resample, tail 180s"]
  B --> C["streams: energy_select mono"]
  C --> D[Silero VAD]
  C --> E["Sherpa diarization - tüm akış"]
  D --> F["VAD kesişim diarization"]
  E --> F
  F --> G[resolve_overlaps]
  G --> H["etiket başına embed_group: 3s pencere, max 6"]
  H --> I["search: aday, score_speaker rerank"]
  I --> J["decide_identity: eşik + margin"]
```

## Kök neden analizi (kodda doğrulanan bulgular)

### A. 2. konuşmacının kaybolması

| # | Bulgu | Kanıt | Etki |
|---|---|---|---|
| A1 | Bir etiketin tüm segmentleri `min_segment_seconds=1.0` altındaysa `embedding_windows` `ValueError` atar → `NoSpeechDetectedError` **tüm dosya** için fırlar; 1. konuşmacının sonucu da kaybolur. | [speaker_engine.py L155-176](file:///c:/Users/topas/Desktop/voiceProject/src/sa_speaker/speaker_engine.py#L155-L176), [windowing.py L26-52](file:///c:/Users/topas/Desktop/voiceProject/src/sa_speaker/embedding/windowing.py#L26-L52) | Kısa cevaplar ("evet", "hayır") veren 2. konuşmacı düşer / dosya hata verir. |
| A2 | Diarization `min_duration_on=0.3`, `min_duration_off=0.5` koda gömülü; kümeleme eşiği tek sabit (0.5). | [sherpa_diarizer.py L57-61](file:///c:/Users/topas/Desktop/voiceProject/src/sa_core/diarization/sherpa_diarizer.py#L57-L61) | 8 kHz telefon sesinde 2. konuşmacı tek kümeye gömülebilir; bu parametreler ayarlanamaz (AGENTS.md: typed config). |
| A3 | `min_speakers=2` ile küme sayısı 1 çıkarsa diarization **zorla 2 kümeye** yeniden çalıştırılıyor; sahte bölme doğrulanmıyor ve tüm model ikinci kez koşuyor. | [sherpa_diarizer.py L82-97](file:///c:/Users/topas/Desktop/voiceProject/src/sa_core/diarization/sherpa_diarizer.py#L82-L97) | Aynı kişi ikiye bölünür (sahte 2. konuşmacı) + iki kat süre. |
| A4 | Aşırı bölünmüş kümeleri birleştiren/ayrı olduğunu doğrulayan adım yok; diarizer (ERes2Net) ile eşleştirme (CAM++) ayrı gömme uzayları. Etiketler bağımsız tanımlanıyor. | `process_with_tracks` | Aynı kimlik iki etikete atanabilir veya gerçek 2. kişi bulunamaz. |
| A5 | `energy_select` her 1 sn'de en yüksek enerjili kanalı seçiyor; iki taraf birlikte konuşurken veya bir kanalda gürültü yüksekken zayıf taraf kırpılıyor, 1 sn sınırlarında süreksizlik oluşuyor; kanal bilgisi atılıyor. | [preprocessor.py L85-98](file:///c:/Users/topas/Desktop/voiceProject/src/sa_core/audio/preprocessor.py#L85-L98) | Zayıf hatlı 2. konuşmacı VAD/diarizer'a hiç ulaşmayabilir. |
| A6 | `max_query_windows=6`; pencere seçimi kalite gözetmeyen `np.linspace` alt-örnekleme. | [windowing.py L53-56](file:///c:/Users/topas/Desktop/voiceProject/src/sa_speaker/embedding/windowing.py#L53-L56) | Az konuşan kişinin en iyi segmenti seçilmeyebilir. |

### B. Benzerlik sonuçlarında tutarsızlık

| # | Bulgu | Kanıt |
|---|---|---|
| B1 | `hybrid` = 0.8·(cos+1)/2 + 0.2·hamming. Kosinüs farkı ~0.4 ile ölçekleniyor; `min_top1_top2_margin=0.05` ve eşik 0.7 bu sıkıştırılmış ölçekte kosinüsteki yaklaşık 0.12'ye denk → gereksiz `INSUFFICIENT_MARGIN`. Hamming rastgele izdüşüm; belgede de zayıf metrik, ağırlıklar ayarlanmamış. | [matching.py L132-136](file:///c:/Users/topas/Desktop/voiceProject/src/sa_speaker/matching.py#L132-L136), [identification.py L31-46](file:///c:/Users/topas/Desktop/voiceProject/src/sa_speaker/identification.py#L31-L46), [base.yaml L50-62](file:///c:/Users/topas/Desktop/voiceProject/config/base.yaml#L50-L62) |
| B2 | Etiketler arası **bağımsız** karar: iki etiket aynı kimliğe MATCH olabilir; bire-bir atama yok. | `process_with_tracks` döngüsü |
| B3 | S-norm/cohort normalizasyonu yok; kalibrasyon yalnızca opsiyonel artifact (`require_calibration=false`). | [calibration.py](file:///c:/Users/topas/Desktop/voiceProject/src/sa_speaker/calibration.py) |
| B4 | Sorgu penceresi sayısı/konumu sorgu süresine bağlı → aynı kişinin skoru kayıttan kayda oynuyor; varyans ölçülmüyor. | windowing + `_aggregate_matrix` |
| B5 | Varsayılan embedding `campplus_cn_common` (Çince model); Türkçe/telefon için redimnet2/ecapa ile karşılaştırma verisi yok. | [base.yaml L39](file:///c:/Users/topas/Desktop/voiceProject/config/base.yaml#L39) |

### C. Performans

| # | Bulgu | Kanıt |
|---|---|---|
| C1 | A3'teki ikinci diarization geçişi. | sherpa_diarizer.py |
| C2 | `score_speaker` her aday için `np.stack` ile referans matrisini ve **hamming kodlarını yeniden** hesaplıyor (indeksteki önceden hesaplı kodlar kullanılmıyor); retrieval aşaması aynı skorları bir kez daha hesaplıyor. | [matching.py L188-202](file:///c:/Users/topas/Desktop/voiceProject/src/sa_speaker/matching.py#L188-L202), [numpy_search.py L49-149](file:///c:/Users/topas/Desktop/voiceProject/src/sa_speaker/search/numpy_search.py#L49-L149) |
| C3 | `intersect_diarization` O(n·m), `resolve_overlaps` O(B·n). | [postprocess.py](file:///c:/Users/topas/Desktop/voiceProject/src/sa_core/diarization/postprocess.py) |
| C4 | `identify_metrics`, `detected_speaker_clips`, `diarize`, `embed_query` aynı dosya için VAD+diarization'ı baştan çalıştırıyor. | speaker_engine.py L241-323 |
| C5 | Etiket başına ayrı embedding batch'i; tek batch'te birleştirilebilir. | `_embed_group` |
| C6 | `SimhashCoder` önbellek anahtarı `vector.tobytes()`; büyük matrislerde pahalı. | [matching.py L62-75](file:///c:/Users/topas/Desktop/voiceProject/src/sa_speaker/matching.py#L62-L75) |

## Kullanıcı Onayı Gereken Kararlar

> [!IMPORTANT]
> **Karar 1 – Diarization yaklaşımı.** Öneri: önce sherpa hattını koruyup üzerine **gömme-doğrulamalı iyileştirme** (Faz 1) eklemek; hedef metrikler tutmazsa Faz 1b: kendi VAD→pencere-embedding (CAM++)→kümeleme hattı. pyannote.audio (HF erişimi/GPU, ağır bağımlılık) şimdilik önerilmiyor.

> [!WARNING]
> **Karar 2 – Davranış değişikliği.** Bir etiketin yeterli konuşması yoksa dosya hatası yerine o etiket için `decision="UNKNOWN", reason="INSUFFICIENT_SPEECH"` dönülür (yeni `reason` değeri; geriye uyumlu ama tüketiciler yeni değeri görür).

> [!WARNING]
> **Karar 3 – Hybrid metrik varsayılanı.** Faz 3 ablasyonu hamming'in katkısı olmadığını gösterirse varsayılan metrik/ağırlıklar değişir ve **mevcut kalibrasyon artifact'i ve eşikler geçersiz olur** (yeniden `calibrate_threshold.py` gerekir).

## Açık Sorular

1. **Etiketli veri:** Gerçek 2 konuşmacılı çağrı kayıtlarından (mümkünse RTTM, olmazsa "kaç kişi / hangisi kayıtlı") örnek verebilir misiniz? Yoksa `data/local` altındaki tek konuşmacılı kayıtlardan **sentetik 2 konuşmacılı karışımlar** üretip (telefon codec'i `scripts/make_telephone_variant.py`) başlarım; gerçek veri gelince doğrulanır.
2. **Kayıt biçimi:** Çağrılar stereo mu (kanal başına bir taraf) yoksa tek kanal mı? Stereo ise A5 için kanal-bilgili diarization en büyük kazancı verir; mono ise atlanır.
3. **İkinci konuşmacı kim?** Katalogda kayıtlı mı (ör. `{telefon}_cc` operatör personası) yoksa bilinmeyen müşteri mi? Bire-bir atama (B2) ve UNKNOWN politikası buna bağlı.
4. **Hedefler:** Önerim: konuşmacı-sayısı doğruluğu ≥ %95, DER ≤ %15, uçtan uca süre baseline'a göre ≥ %35 düşüş. Sizin eşikleriniz farklı mı?
5. **Donanım:** Üretimde CPU mu GPU mu (ONNX/torch seçenekleri ve batch boyutu bunu etkiler)?

## Önerilen Değişiklikler (her faz kendi commit + sürüm artışı)

### Faz 0 – Ölçüm düzeneği (davranış değişmez) · `feat 0.98.0`

- **[NEW]** `src/sa_app/benchmark/two_speaker.py` + `scripts/evaluate_two_speaker.py`: sentetik karışım üretimi (tur uzunluğu, 8 kHz codec, gürültü, örtüşme parametreli) ve gerçek veri manifesti.
- Metrikler: konuşmacı-sayısı doğruluğu, 2. konuşmacı recall'ı, DER (mevcut `diarization_error_rate` yeniden kullanılır), top-1 doğruluğu, FAR/FRR/EER, aynı kişi için skor std'si (tutarlılık), aşama bazlı süre (`StageTiming`).
- Baseline raporu `reports/` altına (Git'e girmez).

### Faz 1 – 2. konuşmacıyı bulma · `feat 0.99.0`

1. **[MODIFY]** `sa_core/config/models.py`, `sherpa_diarizer.py`: `min_duration_on/off` yapılandırılabilir (typed config + docs).
2. **[NEW]** `sa_core/diarization/refine.py` (saf, deterministik): küme centroid'leri arası kosinüs yüksekse birleştir; `min_speakers=2` zorlaması yalnızca gömmeler gerçekten ayrışıyorsa kabul, aksi halde tek konuşmacı + uyarı; tek kümede bimodal dağılım varsa ikinci küme önerisi.
3. **[MODIFY]** `speaker_engine._segments`: stereo ise kanal başına VAD aktivitesiyle etiket önceliği; `energy_select` yerine zayıf tarafı koruyan yumuşak geçişli karışım (ablasyonla seçilir).
4. Faz 1b (yalnızca hedef tutmazsa): CAM++ pencere-gömme + spektral/AHC kümeleme, 2-konuşmacı önceli.

### Faz 2 – Etiket başına sağlam sorgu · `fix 0.99.1`

- **[MODIFY]** `windowing.py`: 1 sn altı segmentleri aynı etiket içinde birleştirerek pencereye tamamla; kalite/süre/SNR'a göre deterministik en iyi N pencere.
- **[MODIFY]** `speaker_engine.process_with_tracks`: `NoSpeechDetectedError` etiket düzeyinde yakalanır → `INSUFFICIENT_SPEECH` (Karar 2); diğer konuşmacının sonucu korunur.
- Testler: `tests/unit/test_diarization_overlap.py` + yeni.

### Faz 3 – Tutarlı eşleştirme · `feat 0.100.0`

- Ablasyon: cosine / hybrid / hamming ağırlıkları → kanıtlı varsayılan (TODO'daki açık maddeler).
- Marj/eşik kararı kosinüs-eşdeğer veya kalibre ölçekte (`decide_identity`).
- **[NEW]** `sa_speaker/cohort.py`: opsiyonel S-norm (`search.score_normalization`, varsayılan kapalı; ablasyonda kazanırsa açılır).
- **[MODIFY]** `process_with_tracks`: etiketler arası bire-bir atama (deterministik); çakışmada düşük skorlu `UNKNOWN` (`DUPLICATE_IDENTITY`).
- `calibrate_threshold.py` ile yeni eşikler; `SCORING_VERSION` artışı.
- Gömme modeli karşılaştırması (campplus / redimnet2 / ecapa); varsayılan değişikliği ayrı karar olarak sunulur.

### Faz 4 – Hız · `fix 0.100.1` (davranış değişirse `feat`)

Önce profil (`StageTiming`, cProfile), sonra yalnızca ölçülen darboğazlar:

- Çift diarization geçişini kaldır (C1).
- `score_speaker`: konuşmacı başına referans matrisi ve hamming kodlarını rebuild'de önceden hesapla; retrieval skorlarını rerank'te yeniden kullan (C2).
- `intersect_diarization` / `resolve_overlaps`: sıralı tarama ile O(n log n), eski==yeni denklik testiyle (C3).
- Aşama önbelleği: `(dosya sha256, config parmak izi)` → VAD+diarization, sınırlı LRU, servis örneğine bağlı (global durum yok) (C4).
- Tüm etiketlerin pencerelerini tek batch'te göm (C5); `SimhashCoder` anahtarı iyileştirme (C6).

### Faz 5 – Belgeler ve kapanış

- `docs/engines/diarization.md`, `similarity-and-search.md`, `docs/architecture/configuration.md`, CHANGELOG, `docs/plans/TODO.md` (biten maddeler kaldırılır).

## Doğrulama Planı

### Otomatik

```powershell
.venv\Scripts\python -m pytest tests/unit
.venv\Scripts\python -m ruff check .
.venv\Scripts\python -m ruff format --check .
.venv\Scripts\python -m mypy
.venv\Scripts\python scripts/evaluate_two_speaker.py --manifest <manifest> --report reports/two-speaker-<faz>.json
python scripts/bump_version.py check
```

- Her faz için önce/sonra metrik tablosu; baseline'a göre regresyon yoksa commit.
- Performans refaktörlerinde eski==yeni denklik testleri (`rtol=1e-6`).
- Model ağırlıkları varsa `tests/integration`.

### Manuel

- UI'da (`/ui`) birkaç gerçek 2 konuşmacılı çağrı: konuşmacı sayısı, etiketler, skor/karar tutarlılığı, süre.
- Aynı dosyayı 5 kez çalıştırıp skorların birebir aynı çıktığını doğrulama.

## Riskler

- Sentetik karışım gerçek çağrıyı tam temsil etmez → gerçek veri gelene kadar sonuçlar ön bulgudur.
- Hybrid/hamming değişimi kalibrasyonu geçersiz kılar (Karar 3).
- `models/model-manifest.json` çalışma ağacında zaten değişik; bu commit'lere **dahil edilmeyecek**.
