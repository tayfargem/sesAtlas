# Cosine similarity ve vektör arama

## Cosine similarity nedir?

İki embedding için cosine similarity:

```text
cos(x, y) = (x · y) / (||x||₂ ||y||₂)
```

Vektörler önceden L2 normalize edildiğinde `||x||₂ = ||y||₂ = 1` olur ve formül yalnız
`x · y` iç çarpımına indirgenir. Bu nedenle hem NumPy hem FAISS aynı temel hesabı yapar.

Teorik aralık `[-1, 1]` olsa da speaker embedding skorlarının pratik dağılımı modele ve veri
domainine bağlıdır. `0.92`, “%92 doğru” veya “%92 güven” demek değildir. Web ekranındaki
`92.0 puan`, yalnız okunabilirlik için `0.9200 × 100` sunumudur; ham skor ayrıca gösterilir.

FAISS'in resmi açıklaması da cosine araması için önce vektörleri normalize edip
`METRIC_INNER_PRODUCT` kullanılmasını önerir:
[FAISS metric ve distance dokümanı](https://github.com/facebookresearch/faiss/wiki/MetricType-and-distances).

## L2 normalizasyon

`utils/normalization.py` sıfır vektörü reddeder ve `float32` birim vektör döndürür. Normalizasyon:

- kayıtlı profillere,
- sorgu embeddingine,
- segment/ref centroidlerine,
- NumPy matrisine ve FAISS'e eklenen vektörlere

uygulanır. Bu tekrarlar savunmacıdır; bir adapter hatası skor uzayını bozmamalıdır.

## NumPy backend

Profiller bir matriste tutulur ve sorgu şu şekilde hesaplanır:

```python
scores = normalized_profile_matrix @ normalized_query
```

Skorlar azalan sırada stable sort ile dizilir. Exact sonuç verir, ek bağımlılık gerektirmez ve
küçük/orta PoC katalogları için basittir. Her servis başlangıcında SQLite profillerinden yeniden
kurulur.

## FAISS backend

Varsayılan yapı `IndexFlatIP + IndexIDMap2` kullanır:

- `IndexFlatIP`: bütün vektörleri tarayan exact inner-product araması
- `IndexIDMap2`: SQLite `int64` internal ID değerlerini korur
- `.faiss` dosyası ve JSON sidecar atomik geçici dosya değişimiyle yazılır
- metadata model anahtarı, boyut, metric, normalizasyon, indeks tipi, vektör sayısı,
  profilleme modu (`profile_mode`) ve `catalog_revision` içerir; `scoring_version=3`
- sub_center modunda her profil için alt merkezler negative kimlikli centroid indeksine eklenir

`search.faiss.index_type` üç biçim alır; ikili taraf float ile aynı seçimi izler:

| `index_type` | float indeks | ikili indeks | Davranış |
|---|---|---|---|
| `flat_ip` (varsayılan) | `IndexFlatIP` | `IndexBinaryFlat` | exact, mevcut format |
| `ivf_flat` | `IndexIVFFlat` (IP) | `IndexBinaryIVF` | approximate; `nlist` küme sayısı, `nprobe` sorgu başına taranan küme |
| `hnsw` | `IndexHNSWFlat` (IP) | `IndexBinaryFlat` | approximate; grafik tabanlı |

Approximate tiplerde `nlist` katalog boyutunu aşarsa katalog boyutuna kırpılır ve hiç veri
eklenmeden rebuild yapılırsa yaklaşım anlamlı olmadığı için flat placeholder kullanılır.
IVF destekli indekslerde `load()` tarafının vektör geri okuması (`reconstruct`) için
add sonrası direct map etkinleştirilir. `index_type` metadata'ya yazılır; yapılandırma
değiştiğinde mevcut disk indeksi `SearchIndexMismatchError` ile uyuşmaz raporlar ve
`search.on_mismatch=rebuild` altında yeni tiple yeniden kurulur. Hibrit skorlama aynı
kalır; approximate indeksler yalnız aday seçimini (recall) daraltabilir.

Başlangıçta SQLite revision ve profil sayısı uyuşmazsa `search.on_mismatch=fail` hata verir;
`rebuild` seçiliyse yalnız uyumlu SQLite profillerinden yeniden kurulur. `profile_mode`, diskteki
indeksin sağlandığı moddan farklıysa (örn. centroid→sub_center geçişi) indeks aynı şekilde
yeniden kurulur. Sonradan eklenen alt merkezler `centroid_index.reconstruct` ile geri okunur ve
sıra korunur (yarık yeniden yazma gerekmez).

FAISS dokümanında `IndexFlatIP` normalize vektörlerde exact cosine araması olarak belirtilir:
[FAISS index türleri](https://github.com/facebookresearch/faiss/wiki/Faiss-indexes).

## Referans kalitesi ve metrik bazlı kalibrasyon

`search.vad_activity_weight` ve `search.snr_weight` sırasıyla VAD konuşma oranı ile
SNR'nin reference rerank ağırlığına katkısını kontrol eder. `snr_saturation_db` SNR
katkısının doyduğu seviyedir. Ağırlıklar `0` olduğunda mevcut kalite/süre/clipping davranışı
korunur. Referans başına `snr_db` veritabanında saklanır ve API yanıtında `snrDb` olarak
görünür.

`search.score_calibration.metric_profiles`, `cosine`, `l2`, `hamming` ve `hybrid`
metrikleri için ayrı Platt sigmoid eğim/kayma değerlerini tutar. Eşleme sırasında
kalibrasyon seçilen metriğin profilinden alınır; eski global `enabled`, `sigmoid_a` ve
`sigmoid_b` alanları geriye uyumlu varsayılanlar olarak korunur. Bu ayarlar calibration
fingerprint'ine de dahil edilir.


Her iki backend de aday konuşmacıları belirlerken **ağırlıklı ortalama** kullanır (max yerine).
Bu, tek bir aykırı pencerenin sıralamayı bozma riskini azaltır.

İki backend de aynı birleşik aday formülünü kullanır:

```text
ref_term(kişi)   = en iyi referansının ağırlıklı pencere ortalaması
cen_term(kişi)   = centroid sütununun skoru (sub_center modunda: en iyi alt merkez skoru)
aday_skoru       = w_ref × ref_term + w_cen × cen_term
```

`w_ref` / `w_cen`, `search.reference_evidence_weight` ve `centroid_evidence_weight`
ayarlarıdır; böylece aday sıralaması `score_speaker` rerank formülüyle aynı kanıt
ağırlıklarını paylaşır.

Sub-center modunda (`enrollment.aggregation=sub_center`) saklanan alt merkezler centroid indeksine
aday vektör olarak eklenir ve konuşmacıya birleştirilir; centroid kanıtı konuşmacının tüm alt
merkezleri ve ana centroidinin en yüksek skorudur:

```text
cen_term(kişi) = max(profili_centroid_skoru, en iyi alt_merkez_skoru)
```

Aynı formulation `score_speaker` içinde `sub_centers` parametresiyle paylaşılır: profil alt
merkezleri sağlandığında her biri ana centroidle aynı şekilde skorlanır ve maksimumu alınır.
Ayrışmış referanslar için alt merkezler tek centroidten daha yüksek kanıt üretir; tek merkeze
dönülen (fallback) profillerde sonuç centroid moduyla aynıdır. FAISS bu vektörleri negative int64
kimliklerle (`-(internal_id × 16) − sub_index − 1`) indeksler ve `_sub_center_by_id` eşlemesiyle
konuşmacıya çözer; NumPy backend aynı matrise alt merkez sütunlarını ekler.

Hybrid metric kullanıldığında referans/centroid terimleri cosine ve hamming
ortalamalarından birleştirilir:

```text
hybrid_score = w_cos × ((cosine + 1) / 2) + w_ham × hamming
```

FAISS tarafında bir metrik için o referansın komşuları bulunamazsa diğer metriğin ortalaması
tek başına kullanılır (ölçek eşlemesiyle). NumPy exact matris kullandığı için her iki metrik
her zaman mevcuttur; bu nedenle uç durumlarda iki backend küçük sapabilir, ancak çok
pencereli parite testi top-1 ve skor yakınsamasını sabitler.

## Referans kalite ağırlıkları

`score_speaker` fonksiyonu referans kalite ağırlıklarını hesaplar:

```text
ref_weight = quality_score × min(speech_duration / D_sat, 1.0) × (1 − clipping_ratio)
```

`D_sat` doğrudan `enrollment.duration_saturation_seconds` ayarından senkronize edilir
(`search.duration_saturation_seconds` alanına fabrika yazar); varsayılan 10 sn'dir.
Uzun süresi olan, temiz ve yüksek kaliteli referanslar ortalama hesaplamada daha fazla ağırlık
taşıır. Ağırlıklar ortalaması 1 olacak şekilde normalize edilir, böylece mutlak skorlar aynı
ölçekte kalır.

## Skor kalibrasyonu

`search.score_calibration` yapılandırması Platt_scaling ile ham skorları [0, 1] aralığına
haritalandırır:

```text
calibrated = 1 / (1 + exp(−(a × score + b)))
```

Varsayılan olarak devre dışıdır. Etkinleştirildiğinde `sigmoid_a` ve `sigmoid_b` parametreleri
ayrICA bir validation setinde belirlenmelidir.

## Ne zaman hangi backend?

| Durum | Öneri |
|---|---|
| Yüzlerce / birkaç bin profil, Windows CPU | NumPy veya FAISS Flat; ikisi de exact |
| Tekrarlanabilir basit PoC | NumPy |
| Diskte indeks, stabil int64 kimlik, büyümeye hazırlık | FAISS Flat |
| Çok büyük katalog ve gecikme baskısı | Ölçüm sonrası HNSW veya IVF; approximate sonuç riski vardır |
| Bellek baskısı | IVF-PQ / scalar quantization; kalite kaybı ayrıca ölçülmeli |

## Alternatif skorlayıcılar

- **Euclidean/L2:** Normalize vektörlerde cosine ile monoton ilişkilidir. `search.l2_transform`
  ile dönüşüm fonksiyonu seçilebilir: `linear` (varsayılan, `1-d/2`), `exponential` (`exp(-d)`,
  daha iyi ayrım), `squared` (`1-(d/2)^2`, büyük uzaklıkları daha çok cezalandırır).
- **PLDA:** Speaker embedding dağılımını modelleyebilir; eğitim/domain uyarlama verisi ister.
- **Mahalanobis / metric learning:** Domain için öğrenilmiş uzaklık; yanlış bölünmede overfit riski.
- **Cohort normalization (Z/T/S-norm):** Skoru cohort konuşmacılarla normalize eder; ek katalog ve
  hesap maliyeti getirir.
- **Kalibre edilmiş olasılık:** Lojistik regresyon gibi yöntemlerle ayrı calibration setinde
  üretilebilir. Ham cosine skoru doğrudan olasılığa çevirmek doğru değildir.

## Threshold nasıl seçilir?

Varsayılan `0.70` yalnız başlangıç değeridir. Üretim eşiği hedef domain'de same/different trial
manifestiyle belirlenmelidir. `calibrate-threshold` akışı EER eşiği ile hedef FAR adaylarını
raporlar; YAML'ı otomatik değiştirmez. Telefon, mikrofon, dil ve gürültü değiştiğinde eşik yeniden
ölçülmelidir.

## Ayarlanabilir eşleme parametreleri

Tüm eşleme ağırlıkları YAML yapılandırmasıyla ayarlanabilir:

| Parametre | Varsayılan | Açıklama |
|---|---|---|
| `search.hybrid.cosine_weight` | 0.8 | Hybrid metric'te cosine ağırlığı |
| `search.hybrid.hamming_weight` | 0.2 | Hybrid metric'te hamming ağırlığı |
| `search.reference_evidence_weight` | 0.75 | Referans kanıtı ağırlığı |
| `search.centroid_evidence_weight` | 0.25 | Centroid kanıtı ağırlığı |
| `search.l2_transform` | linear | L2 dönüşüm fonksiyonu (linear/exponential/squared) |
| `search.score_calibration.enabled` | false | Platt scaling kalibrasyonu |
| `search.score_calibration.sigmoid_a` | 1.0 | Platt scaling eğimi |
| `search.score_calibration.sigmoid_b` | 0.0 | Platt scaling oturuşu |
| `search.faiss.index_type` | flat_ip | FAISS indeks biçimi (flat_ip/ivf_flat/hnsw) |
| `search.faiss.nlist` | 64 | IVFFlat/IndexBinaryIVF küme sayısı |
| `search.faiss.nprobe` | 4 | IVF sorgu başına taranan küme sayısı |

Otomatik ayarlama (grid search / Bayesian optimization) henüz uygulanmamıştır, ancak tüm
ağırlıklar kullanıcı tarafından validation verisiyle ayarlanabilir.

## Paket sınırı ve `SpeakerEngine`

Bu dokümandaki tüm parçalar `sa_speaker` paketindedir ve yalnızca `sa_core` üzerine
kurulur; başka bir motoru veya host katmanını içe aktarmazlar. Motorun başsız (headless)
giriş noktası `SpeakerEngine` cephe sınıfıdır:

```python
from sa_speaker import create_speaker_engine

engine = create_speaker_engine(config)        # config: SpeakerSettings
result = engine.process("call.wav")           # ProcessingResult
engine.verify("call.wav", "SPK_001")          # VerificationResult
engine.diarize("call.wav")                    # list[DiarizedSegment]
engine.enroll("SPK_002", ["a.wav", "b.wav"])  # EnrollmentResult
engine.rebuild_index()                        # katalog değişiminden sonra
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
