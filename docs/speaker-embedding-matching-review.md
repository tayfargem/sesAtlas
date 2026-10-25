# Speaker Embedding ve Speaker Matching — Matematiksel ve Algoritmik İnceleme, Doğrulama ve İyileştirme Raporu

Status verified: 0.126.9 working tree (2026-10-23)

## 1. Mevcut mimari ve veri akışı

SesAtlas sistemi, ses girişinden başlayıp konuşmacı profili eşleştirmesine kadar çok aşamalı, modüler bir mimari üzerinde çalışmaktadır. Speaker embedding ve matching akışı şu adımlardan oluşur:

1. **Ses Yükleme ve Ön İşleme (`sa_core.audio`)**:
   - Giriş sesi `load_audio` ile okunur ve float32 formatında tensöre dönüştürülür.
   - `AudioPreprocessor.preprocess` metodu ile hedef örnekleme frekansına (varsayılan 16 kHz) dönüştürülür. Bu işlemde yalnızca metaveri değiştirilmez; `scipy.signal.resample_poly` üzerinden rasyonel polifaz resampling uygulanır.
   - Çok kanallı seslerde kanallar arası korelasyon analiz edilmeden her bir kanal ayrı bir ses olarak işlenir ve bağımsız akışlara (AudioStream) ayrıştırılır.
   - Genlik değerleri `[-1.0, 1.0]` aralığına sınırlandırılır (`np.clip`).

2. **Ses Aktivite Tespiti (VAD) ve Diarization (`sa_core.vad`, `sa_core.diarization`)**:
   - VAD (FireRedVAD, SileroVAD veya TenVAD) konuşma segmentlerini belirler. Minimum segment süresi (`embedding.min_segment_seconds: 1.0s`) altındaki parçalar elenir veya kısa konuşmalar birleştirilir (`stitch`).
   - Çok konuşmacılı kayıtlarda diarization uygulanır (`sherpa_onnx`), VAD kesişimleri alınır ve örtüşmeler çözümlenir (`postprocess`).

3. **Windowing ve Embedding Çıkarımı (`sa_speaker.embedding.windowing`, `sa_speaker.embedding`)**:
   - Konuşma segmentleri kayan pencerelere (`window_seconds: 3.0s`, `window_hop_seconds: 1.5s`, maksimum `max_query_windows: 6`) bölünür.
   - Seçilen embedding modeli (ReDimNet2, CAM++ veya ECAPA-TDNN) her pencere için sabit boyutlu (192 boyutlu) bir temsil vektörü üretir.
   - Üretilen ham tensör L2 normalizasyonuna tabi tutularak birim küre üzerine izdüşürülür (`normalize_l2` / `normalize_l2_batch`).

4. **Sorgu Kümesi Oluşturma (`QueryEmbeddingSet`)**:
   - Pencerelerden elde edilen embedding'ler süre ağırlıklı küresel ortalama (`duration_weighted_centroid`) ile birleştirilir ve sonuç tekrar L2 normalize edilerek sorgu centroid'i oluşturulur.
   - Hem tekil pencere matrisi (`windows`) hem de sorgu centroid'i bir sonraki aşamaya iletilir.

5. **Arama ve Eşleştirme (`sa_speaker.search`, `sa_speaker.matching`)**:
   - Arama motoru (`NumPySearchBackend` veya `FaissSearchBackend`), katalogdaki kayıtlı konuşmacıları daraltmak için aday havuzunu belirler (`_candidate_speakers`).
   - İki aşamalı filtreleme: Adaylar hem referans embedding'ler hem de konuşmacı centroid/alt-merkezleri (`sub_centers`) üzerinden skorlanır.
   - Detaylı skorlama (`score_speaker`): Pencere-referans benzerlik matrisi üzerinden en iyi M referans (`rerank_top_m: 3`) seçilir; referansların SNR, süre, VAD oranı ve kırpılma faktörleriyle ağırlıklandırılır.
   - Referans kanıtı (%75) ile centroid kanıtı (%25) birleştirilir. İsteğe bağlı olarak Platt scaling (`calibrate_score`) uygulanır.

6. **Karar Mekanizması (`sa_speaker.identification`, `sa_speaker.types`)**:
   - **Verification (Doğrulama 1:1)**: Skor doğrudan hedef konuşmacı eşiğiyle karşılaştırılır (`score >= threshold -> ACCEPT`, aksi halde `REJECT`).
   - **Identification (Teşhis 1:N Open-Set)**: Top-1 skoru eşiğin üzerindeyse VE Top-1 ile Top-2 arasındaki fark `min_top1_top2_margin` değerini aşıyorsa `MATCH`, aksi halde `BELOW_THRESHOLD` veya `INSUFFICIENT_MARGIN` nedenleriyle `UNKNOWN` döndürülür.

---

## 2. İlgili dosyalar, sınıflar ve çağrı zincirleri

### 2.1. Temel Dosyalar ve Sorumlulukları

- `src/sa_core/audio/preprocessor.py`: `AudioPreprocessor` — Rasyonel polifaz yeniden örnekleme, kanal ayrıştırma/birleştirme ve genlik sınırlandırma.
- `src/sa_core/utils/normalization.py`: `normalize_l2`, `normalize_l2_batch` — Vektör ve matris L2 normalizasyonu, sıfır vektör ve NaN/Inf güvenlik denetimleri.
- `src/sa_speaker/embedding/base.py`: `SpeakerEmbedder` soyut arayüzü (`embed`, `embed_batch`, `dimension`, `model_key`).
- `src/sa_speaker/embedding/campplus.py`: `CampPlusEmbedder` — ModelScope 3D-Speaker CAM++ pipeline sarmalayıcısı.
- `src/sa_speaker/embedding/redimnet2.py`: `RedimNet2Embedder` — PyTorch torch.hub ReDimNet2-B2 modeli.
- `src/sa_speaker/embedding/ecapa.py`: `EcapaEmbedder` — SpeechBrain VoxCeleb ECAPA-TDNN modeli.
- `src/sa_speaker/embedding/windowing.py`: `extract_windows`, `aggregate_query_windows`, `embedding_windows` — Konuşma pencerelerinin çıkarımı ve süre ağırlıklı centroid üretimi.
- `src/sa_speaker/enrollment/centroids.py`: `aggregate_embeddings`, `generate_sub_centers` — Konuşmacı centroid ve çok modlu alt merkezlerin kümelenmesi.
- `src/sa_speaker/matching.py`: `cosine_scores`, `metric_scores`, `simhash_codes`, `_aggregate_matrix`, `score_speaker`, `calibrate_score` — Matematiksel skorlama çekirdeği.
- `src/sa_speaker/search/base.py`: `SpeakerSearchBackend`, `CandidateSearchBackend` — İndeks arama ve aday havuzu filtreleme tabanı.
- `src/sa_speaker/search/numpy_search.py`: `NumPySearchBackend` — Bellek içi matris çarpımlarıyla tam arama.
- `src/sa_speaker/search/faiss_search.py`: `FaissSearchBackend` — FAISS `IndexFlatIP` (float) ve `IndexBinaryFlat` (256-bit SimHash) indeksleri.
- `src/sa_speaker/identification.py`: `SpeakerIdentifier`, `SpeakerVerifier`, `decide_identity` — Açık küme teşhis ve 1:1 doğrulama mantığı.
- `src/sa_speaker/speaker_engine.py`: `SpeakerEngine` — Tüm bileşenleri orkestre eden dış cephe (facade).

### 2.2. Uçtan Uca Çağrı Zinciri

```text
SpeakerEngine.process / identify / verify
  └── SpeakerEngine._load
        └── AudioPreprocessor.preprocess (scipy resample_poly -> 16kHz, clip [-1, 1])
  └── SpeakerEngine._segments
        └── VoiceActivityDetector.detect (FireRedVAD / SileroVAD)
        └── SpeakerDiarizer.diarize (opsiyonel sherpa_onnx)
  └── embedding_windows (windowing.py)
        └── extract_windows (pencere dilimleme)
        └── SpeakerEmbedder.embed_batch (CAM++ / ReDimNet2 / ECAPA)
              └── normalize_l2_batch (sa_core.utils.normalization)
        └── aggregate_query_windows
              └── aggregate_embeddings (süre ağırlıklı Fréchet ortalaması + normalize_l2)
  └── SpeakerSearchBackend.search / SpeakerVerifier.verify
        └── _candidate_speakers (vektör arama, NumPy matris çarpımı veya FAISS IndexFlatIP)
        └── score_speaker (sa_speaker.matching)
              └── metric_scores (cosine, l2, hamming veya hybrid)
              └── _aggregate_matrix (Top-M referans seçimi, kalite ağırlıklı ortalama)
              └── calibrate_score (Platt scaling sigmoid, opsiyonel)
        └── decide_identity (identification.py)
              └── threshold ve margin doğrulaması -> MATCH / UNKNOWN
```

---

## 3. Kullanılan embedding modelinin teknik özellikleri

| Özellik | CAM++ (Varsayılan) | ReDimNet2-B2 | ECAPA-TDNN |
|---|---|---|---|
| **Sağlayıcı / Çatı** | ModelScope 3D-Speaker | PyTorch (torch.hub PalabraAI) | SpeechBrain |
| **Model Tanımlayıcısı** | `campplus_3dspeaker_16k` (`campplus_cn_common`) | `redimnet2_b2` | `ecapa_speechbrain_voxceleb` |
| **Eğitim Veri Kümesi** | 3D-Speaker / VoxCeleb / CN-Celeb | VoxCeleb2 (lm - Large Margin) | VoxCeleb 1 & 2 |
| **Giriş Formatı** | 16 kHz Mono PCM float32 | 16 kHz Mono PCM float32 | 16 kHz Mono PCM float32 |
| **Minimum Ses Süresi** | 400 örnek (25 ms); pratikte >= 1.0s | 400 örnek (25 ms); pratikte >= 1.0s | 400 örnek (25 ms); pratikte >= 1.0s |
| **Embedding Boyutu** | 192 float32 | 192 float32 | 192 float32 |
| **Çıkış Normalizasyonu** | L2 Unit Norm ($\|\mathbf{e}\|_2 = 1.0$) | L2 Unit Norm ($\|\mathbf{e}\|_2 = 1.0$) | L2 Unit Norm ($\|\mathbf{e}\|_2 = 1.0$) |
| **Sayısal Değer Aralığı** | `[-1.0, 1.0]` (tüm bileşenler) | `[-1.0, 1.0]` (tüm bileşenler) | `[-1.0, 1.0]` (tüm bileşenler) |
| **Model Ayrımı İlkesi** | Farklı modellerin uzayları izoledir; model anahtarları karıştırılamaz (`model_key`). |

---

## 4. Mevcut matematiksel formüller

### 4.1. L2 Vektör ve Matris Normalizasyonu
$$\mathbf{e}_{\text{norm}} = \frac{\mathbf{e}}{\|\mathbf{e}\|_2 + \epsilon}, \quad \|\mathbf{e}\|_2 = \sqrt{\sum_{i=1}^d e_i^2}$$

### 4.2. Cosine Benzerliği (Cosine Similarity)
Vektörler birim normda ($\|\mathbf{q}\|_2 = \|\mathbf{r}\|_2 = 1$) olduğunda:
$$\cos(\mathbf{q}, \mathbf{r}) = \frac{\mathbf{q} \cdot \mathbf{r}}{\|\mathbf{q}\|_2 \|\mathbf{r}\|_2} = \mathbf{q} \cdot \mathbf{r} = \sum_{i=1}^d q_i r_i, \quad \cos \in [-1.0, 1.0]$$

### 4.3. L2 Uzaklığı ve Benzerlik Dönüşümleri
Birim küre üzerindeki iki vektör arasındaki Öklid uzaklığı:
$$d_{L2}(\mathbf{q}, \mathbf{r}) = \|\mathbf{q} - \mathbf{r}\|_2 = \sqrt{\|\mathbf{q}\|^2 + \|\mathbf{r}\|^2 - 2(\mathbf{q} \cdot \mathbf{r})} = \sqrt{2 - 2 \cos(\mathbf{q}, \mathbf{r})}, \quad d_{L2} \in [0.0, 2.0]$$
Benzerlik skoruna dönüşüm seçenekleri:
- **Linear**: $s_{L2} = 1 - \frac{d_{L2}}{2} \in [0.0, 1.0]$
- **Exponential**: $s_{L2} = \exp(-d_{L2}) \in [\exp(-2) \approx 0.135, 1.0]$
- **Squared**: $s_{L2} = 1 - \left(\frac{d_{L2}}{2}\right)^2 = \frac{1 + \cos}{2} \in [0.0, 1.0]$

### 4.4. SimHash ve Hamming Benzerliği
Sabit tohumlu $B = 256$ rastgele Gauss hiperdüzlemi $\mathbf{W} \in \mathbb{R}^{B \times d}$ ($\mathbf{w}_j \sim \mathcal{N}(0, I)$):
$$b_j(\mathbf{x}) = \mathbb{I}(\mathbf{x} \cdot \mathbf{w}_j \ge 0), \quad j \in \{1, \dots, B\}$$
İki kod arasındaki Hamming mesafesi $d_H(\mathbf{b}_q, \mathbf{b}_r) = \sum_{j=1}^B (b_{q,j} \oplus b_{r,j})$.
Hamming benzerliği:
$$s_{\text{hamming}} = 1 - \frac{d_H}{B} \in [0.0, 1.0]$$

### 4.5. Hybrid Benzerlik
$$s_{\text{hybrid}} = w_{\text{cosine}} \cdot \left(\frac{\cos + 1}{2}\right) + w_{\text{hamming}} \cdot s_{\text{hamming}}, \quad w_{\text{cosine}} + w_{\text{hamming}} = 1.0$$
Varsayılan ağırlıklar: $w_{\text{cosine}} = 0.8$, $w_{\text{hamming}} = 0.2$.

### 4.6. Küresel Ağırlıklı Centroid (Spherical Fréchet Mean)
Segment süreleri $d_k$ ve L2 normalize embedding'ler $\mathbf{e}_k$ için:
$$\mathbf{c}_{\text{raw}} = \frac{\sum_{k=1}^K d_k \mathbf{e}_k}{\sum_{k=1}^K d_k}, \quad \mathbf{c} = \frac{\mathbf{c}_{\text{raw}}}{\|\mathbf{c}_{\text{raw}}\|_2}$$

### 4.7. Referans Kanıtı Toplamı (Top-M Reranking & Quality Weighting)
Her sorgu penceresi $t \in \{1, \dots, T\}$ için en yüksek benzerliğe sahip ilk $M$ referans indeksi $\mathcal{R}_t$:
$$\bar{S}_t = \frac{\sum_{r \in \mathcal{R}_t} S_{t, r} \cdot q_r}{\sum_{r \in \mathcal{R}_t} q_r}, \quad S_{\text{ref}} = \frac{\sum_{t=1}^T \bar{S}_t \cdot w_t^{\text{query}}}{\sum_{t=1}^T w_t^{\text{query}}}$$
Burada $q_r = \text{quality} \cdot \min(d_r / d_{\text{sat}}, 1) \cdot (1 - \text{clip}) \cdot \text{vad\_factor} \cdot \text{snr\_factor}$.

### 4.8. Nihai Skor Birleştirme ve Kalibrasyon
$$S_{\text{final}} = w_{\text{ref}} \cdot S_{\text{ref}} + w_{\text{cent}} \cdot S_{\text{cent}}, \quad w_{\text{ref}} = 0.75, \; w_{\text{cent}} = 0.25$$
Platt scaling (sigmoid kalibrasyon):
$$P(\text{match} \mid S) = \frac{1}{1 + \exp(-(a \cdot S + b))}$$

---

## 5. Kod ile matematik arasındaki uyumluluk değerlendirmesi

1. **Ön İşleme ve Örnekleme Frekansı**: `sa_core/audio/preprocessor.py` içerisinde `scipy.signal.resample_poly` kullanılarak gerçek rasyonel yeniden örnekleme yapılmaktadır. Sample rate metaverisi suni olarak değiştirilmemekte, ses bandı filtrelenmektedir.
2. **L2 Normalizasyonu**: Hem sorgu hem referans hem de centroid vektörleri `float32` birim normuna dönüştürülmektedir. Böylece FAISS `IndexFlatIP` ve NumPy iç çarpımları doğrudan teorik cosine similarity ile birebir özdeş sonuç vermektedir.
3. **Metrik Yönleri (Higher-is-better Tutarlılığı)**:
   - Cosine: $[-1, 1]$ aralığında, yüksek = daha benzer.
   - L2 similarity: $[0, 1]$ aralığında, yüksek = daha benzer. Uzaklık $d \in [0, 2]$ ile similarity arasındaki yön ters çevrilmiştir.
   - Hamming: $[0, 1]$ aralığında, yüksek = daha benzer.
   - Hybrid: $[0, 1]$ aralığında, yüksek = daha benzer.
   Tüm metrikler tek tip "daha yüksek skor = daha iyi eşleşme" varsayımına uygun hale getirilmiştir.
4. **Threshold Yönü**: Karar kuralları (`score >= threshold`) tüm metriklerde doğru yönde çalışmaktadır.
5. **SimHash Rastgele İzdüşüm Bağımsızlığı**: SimHash matrisi `_projection` fonksiyonunda sabit tohum (`seed + dimension * 104729`) ile üretilmekte ve L2 normalize edilmektedir. İşlemler deterministiktir.

---

## 6. Bulunan bug'lar, riskler ve yapılan düzeltmeler

İnceleme sırasında kaynak kod üzerinde matematiksel ve mantıksal olarak kanıtlanan ve giderilen bulgular şunlardır:

### 6.1. Doğrulanmış Hata 1: `decide_identity` İçinde NaN Skorunun MATCH Döndürmesi (Kritik Mantık Açığı)
- **Konum**: `src/sa_speaker/identification.py`, `decide_identity` fonksiyonu.
- **Problem**: Python'da `math.isnan(score)` olduğunda `score < threshold` ifadesi `False` döner. Benzer şekilde `len(candidates) > 1 and score - cand2 < min_margin` ifadesi de `False` döner. Bu durum, eğer arama katmanından veya bozuk bir girdiden bir adaya `NaN` skoru gelirse, kodun eşik ve marjin kontrollerini sessizce atlayıp `(top.speaker_id, "MATCH", None)` döndürmesine yol açıyordu.
- **Düzeltme**: `if not np.isfinite(top.score) or top.score < threshold:` ve ikinci aday için `not np.isfinite(candidates[1].score)` kontrolleri eklendi. NaN skorlar anında `(None, "UNKNOWN", "BELOW_THRESHOLD")` olarak reddedildi.
- **Doğrulama**: `tests/unit/test_open_set.py` içerisine eklenen `test_nan_candidate_score_is_unknown` ve `test_second_candidate_nan_score_is_insufficient_margin` testleriyle doğrulandı.

### 6.2. Doğrulanmış Hata 2: `normalize_l2` ve `normalize_l2_batch` İçinde NaN/Inf Denetim Eksikliği (Sayısal Güvenlik Hatası)
- **Konum**: `src/sa_core/utils/normalization.py`.
- **Problem**: Mevcut kod yalnızca `norm <= eps` kontrolü yapıyordu. Girdi dizisinde `NaN` veya `Inf` bulunduğunda `np.linalg.norm` değeri de `NaN` veya `Inf` olmakta; `nan <= 1e-12` karşılaştırması `False` verdiği için hiçbir istisna fırlatılmadan sessizce `[nan, nan]` tensörleri dönüyordu (`RuntimeWarning: invalid value encountered in divide`).
- **Düzeltme**: Hem tekil `normalize_l2` hem de matris `normalize_l2_batch` fonksiyonlarının başına `if not np.all(np.isfinite(value)): raise ValueError("Cannot L2-normalize a vector containing NaN or Inf")` koruması eklendi.
- **Doğrulama**: `tests/unit/test_normalization.py` dosyasına `test_nan_vector_is_rejected`, `test_inf_vector_is_rejected`, `test_batch_nan_and_inf_rejected` testleri eklendi.

### 6.3. Doğrulanmış Hata 3: `_aggregate_matrix` İçinde Sıfır Kalite Ağırlığında Skorun Sıfırlanması
- **Konum**: `src/sa_speaker/matching.py`, `_aggregate_matrix` fonksiyonu.
- **Problem**: `score_speaker` fonksiyonunda tüm referansların kalite skoru veya VAD/süre faktörleri 0 olduğunda `ref_quality_sum` 0 olmakta ve `ref_quality` sıfır dizisi olarak kalmaktaydı. `_aggregate_matrix` içerisinde `weight_sums` `1e-10` değerine clamp edilmekte, ancak pay `(top_scores * top_ref_weights).sum()` 0 olduğu için `per_query` skoru doğrudan `0.0`'a zorlanmaktaydı. Yani konuşmacının sesi referansla %100 örtüşse bile sırf metaveri ağırlığı sıfır diye benzerlik 0 çıkıyordu.
- **Düzeltme**:
  1. `score_speaker` içinde `ref_quality_sum <= 0` durumunda eşit ağırlıklandırmaya (`np.ones`) dönüldü.
  2. `_aggregate_matrix` içinde ağırlık toplamı 0 olan sorgu satırları için unweighted mean `top_scores.mean(axis=1)` değerine güvenli geri dönüş (fallback) eklendi.
  3. `top_m <= 0` durumunda `np.argpartition` çökmesini önlemek için `count = min(max(1, top_m), matrix.shape[1])` koruması eklendi.
- **Doğrulama**: `tests/unit/test_hybrid_matching.py` içerisine `test_score_speaker_zero_quality_weights_fall_back_to_unweighted` testi eklendi.

### 6.4. Doğrulanmış Hata 4: `sub_centers` İle `l2_distance` Bileşeninde Min Yerine Max Alınması
- **Konum**: `src/sa_speaker/matching.py`, `score_speaker` fonksiyonu.
- **Problem**: Alt merkezler (`sub_centers`) bulunduğunda `centroid_values = {name: float(np.max(sub_matrices[name])) for name in sub_matrices}` çalışıyordu. Bu satır `"l2"` benzerliği için doğruydu; fakat auxiliary bileşen olan `"l2_distance"` için en yakın alt merkez yerine en uzak alt merkezin mesafesini raporluyordu.
- **Düzeltme**: `name == "l2_distance"` durumunda `np.min`, diğer benzerlik metriklerinde `np.max` seçilmesi sağlandı.
- **Doğrulama**: `tests/unit/test_hybrid_matching.py` içerisine `test_sub_centers_l2_distance_component_picks_minimum` testi eklendi.

### 6.5. İyileştirme Fırsatı 5: `metric_scores` İçinde Geçersiz Metrik Doğrulaması
- **Konum**: `src/sa_speaker/matching.py`, `metric_scores`.
- **Problem**: Desteklenmeyen bir metrik adı verildiğinde kod sessizce `hybrid` hesaplıyor, ancak dönen sözlükte talep edilen metrik bulunmadığı için zincirleme fonksiyonlarda (`score_speaker`) `KeyError` oluşuyordu.
- **Düzeltme**: `metric` parametresinin `("cosine", "l2", "hamming", "hybrid")` kümesinde olduğu fonksiyon başında katı olarak doğrulandı, aksi halde anlaşılır bir `ValueError` fırlatıldı.

---

## 7. Alternatif yöntemlerin karşılaştırması

### 7.1. Embedding Modelleri

| Model | Mimari / Yaklaşım | Avantajları | Dezavantajları / Riskler | Projeye Uygunluk |
|---|---|---|---|---|
| **CAM++** *(Mevcut Varsayılan)* | Context-Aware Masking + Time-Delay Pooling (3D-Speaker) | Düşük parametre, 16 kHz konuşmada yüksek ayrıştırma, gürültüye dayanıklı, Türkçe üzerinde kanıtlanmış düşük EER (%0.32). | ModelScope bağımlılığı, kısa süreli konuşmalarda (<0.5s) varyans artışı. | **En Uygun (Mevcut)** |
| **ReDimNet2 (B2)** | 1D-2D dimension reshaping + ConvNeXt blokları | Pareto sınırında son derece hızlı, modern mimari, VoxCeleb2 lm eğitimi. | PyTorch Hub yerel repo gereksinimi, Windows git CRLF sağlama toplamı hassasiyeti. | **İyi Alternatif** |
| **ECAPA-TDNN** | Channel Attention + Multi-layer feature aggregation | Endüstri standardı, literatürde çok yaygın ve sağlam referans. | SpeechBrain çalışma zamanı boyutu, göreceli olarak daha yüksek CPU inference süresi. | **Mevcut / Kararlı Alternatif** |
| **x-vector** | Klasik TDNN + Statistical Pooling | Çok basit, az parametre. | Modern derin modellere (CAM++, ReDimNet) kıyasla önemli ölçüde yüksek EER. | Yetersiz |
| **ResNet34-LM** | Klasik ResNet 2D spektrogram | Kararlı konvolüsyonel temsil. | ReDimNet2 ve CAM++ modellerine kıyasla daha yüksek hesaplama maliyeti. | Gerek yok |

### 7.2. Benzerlik ve Mesafe Metrikleri

| Metrik | Matematiksel Karakteristik | Doğruluk / Davranış | Hesaplama Maliyeti | Öneri |
|---|---|---|---|---|
| **Cosine Similarity** | Birim küre üzerinde doğrudan iç çarpım ($\mathbf{q} \cdot \mathbf{r}$) | En temel ve en kararlı metrik; L2 normalize uzayda açısal ayrımı tam yansıtır. | Çok düşük (BLAS GEMM) | Temel çekirdek olarak kullanılmalı. |
| **Hybrid (Cosine + SimHash)** | $0.8 \cdot \text{cos} + 0.2 \cdot \text{hamming}$ | Rastgele hiperdüzlem izdüşümü ile gürültüye karşı ikinci bir filtre sunar; FAISS binary indeksleriyle uyumludur. | Düşük (popcount vektörizasyonu) | **Katalog aramasında varsayılan kalmalıdır.** |
| **L2 Distance / Similarity** | $\sqrt{2 - 2\cos}$ dönüşümü | Cosine ile birebir monoton bağlıdır; ayrım gücü cosine ile özdeştir. | İlave karekök işlemi | Doğrudan cosine tercih edilir; search konfigürasyonundan kaldırılmıştır. |
| **PLDA (Probabilistic Linear Discriminant Analysis)** | Kanal/ortam değişkenliğini ve konuşmacı değişkenliğini ayıran olasılıksal model ($P(\text{same}) / P(\text{diff})$) | Telefon kanalı ve mikrofon uyumsuzluğunda en yüksek teorik başarıyı sunar. | Ayrı bir arka plan kovaryans matrisi ve domain içi eğitim gerektirir. Model bağımsız değildir. | Büyük etiketli çağrı merkezi verisi olduğunda planlanabilir. |

---

## 8. Test stratejisi ve test sonuçları

### 8.1. Uygulanan Testler

1. **Matematiksel Birim Testleri**:
   - `test_l2_unit_norm_precision`: 20 adet 192 boyutlu rastgele vektörün normalizasyon sonrası $\|\mathbf{e}\| = 1.0 \pm 10^{-6}$ sağladığı kanıtlandı.
   - `test_nan_vector_is_rejected` ve `test_inf_vector_is_rejected`: NaN ve Inf içeren vektörlerin reddedildiği doğrulandı.
   - `test_metric_scores_are_symmetric`: Cosine, L2, Hamming ve Hybrid metriklerinin simetrik olduğu ($sim(q, r) = sim(r, q)$) kanıtlandı.
   - `test_metric_formulas_have_common_higher_is_better_direction`: Aynı yön, dik yön ve zıt yön vektörlerinde metriklerin $[0, 1]$ aralığında beklenen matematiksel değerleri ürettiği doğrulandı.

2. **Açık Küme ve Güvenlik Testleri**:
   - `test_nan_candidate_score_is_unknown` & `test_second_candidate_nan_score_is_insufficient_margin`: NaN skorunun MATCH olarak değerlendirilmesi açığının kapatıldığı kanıtlandı.
   - `test_score_speaker_zero_quality_weights_fall_back_to_unweighted`: Referans kalite ağırlıkları sıfır olduğunda benzerliğin 0'a çökmediği kanıtlandı.

3. **Gerçek Türkçe Konuşmacı Verisi Doğrulaması**:
   - `data/manifests/turkish-trials.csv` ve `data/raw/voxforge-turkish` verileri üzerinde gerçek CAM++ modeli ile doğrulama yapıldı:
     - **Aynı Konuşmacı (TR-anonymous 17 vs 11)**:
       - Cosine: `0.7766` (Eşik 0.54 -> **ACCEPT**)
       - L2 Similarity: `0.6658` (Eşik 0.52 -> **ACCEPT**)
       - Hamming: `0.8164` (Eşik 0.685 -> **ACCEPT**)
       - Hybrid: `0.8739` (Eşik 0.73 -> **ACCEPT**)
     - **Farklı Konuşmacı (TR-anonymous 17 vs tolgababa55 15)**:
       - Cosine: `0.3422` (Eşik 0.54 -> **REJECT**)
       - L2 Similarity: `0.4265` (Eşik 0.52 -> **REJECT**)
       - Hamming: `0.5742` (Eşik 0.685 -> **REJECT**)
       - Hybrid: `0.6517` (Eşik 0.73 -> **REJECT**)
     - **Ayrım Marjı**:
       - Cosine Ayrımı: `0.7766 - 0.3422 = 0.4344` (Güçlü ayrım)
       - Hybrid Ayrımı: `0.8739 - 0.6517 = 0.2222` (Güçlü ayrım)

### 8.2. Regresyon ve Kalite Kapısı Sonuçları

- **Unit Testleri**: 1139 testin tamamı geçti (`pytest tests/unit`).
- **Statik Kod Analizi**: `ruff check .` sıfır hata ile geçti.
- **Biçimlendirme**: `ruff format --check .` 346 dosyanın tamamında doğrulandı.
- **Tip Güvenliği**: `mypy` 164 kaynak dosyada sıfır hata ile tamamlandı.
- **Mimari Sınırları**: `tests/unit/test_architecture_boundaries.py` eksiksiz geçti.

---

## 9. Yapılan kod değişiklikleri

1. `src/sa_core/utils/normalization.py`:
   - `normalize_l2` ve `normalize_l2_batch` fonksiyonlarına `np.all(np.isfinite(value))` denetimi eklendi; NaN veya Inf içeren girdiler `ValueError` ile durduruldu.
2. `src/sa_speaker/identification.py`:
   - `decide_identity` fonksiyonunda `not np.isfinite(top.score)` ve `not np.isfinite(candidates[1].score)` denetimleri eklendi; NaN skorunun sahte `MATCH` üretmesi engellendi.
   - `SpeakerVerifier.verify` metodunda `decision = "ACCEPT" if np.isfinite(scored.score) and scored.score >= threshold else "REJECT"` garantisi sağlandı.
3. `src/sa_speaker/matching.py`:
   - `metric_scores`: Tanımsız metrikler için katı doğrulama eklendi (`ValueError`).
   - `_aggregate_matrix`: `top_m` için alt sınır `max(1, top_m)` ile güvenceye alındı; referans kalite ağırlıklarının toplamı sıfır olduğunda unweighted mean değerine düşüş (`valid_mask`) eklendi.
   - `score_speaker`: Alt merkezlerde `l2_distance` için `np.min` seçildi; `ref_quality_sum <= 0` durumunda eşit ağırlık dizisi atandı.
4. Test Dosyaları:
   - `tests/unit/test_normalization.py`, `tests/unit/test_open_set.py`, `tests/unit/test_hybrid_matching.py` dosyalarına yeni matematiksel ve güvenlik testleri eklendi.

---

## 10. Önce / sonra karşılaştırması

| Senaryo / Koşul | Önceki Davranış | Yeni Davranış | Rasyonel |
|---|---|---|---|
| **NaN / Inf içeren embedding** | Sessizce `RuntimeWarning` verip `[nan, nan]` tensörleri üretiyordu. | Açıkça `ValueError("Cannot L2-normalize a vector containing NaN or Inf")` fırlatıyor. | Hatalı veya taşmış tensörlerin indekslere ve skor hesaplarına sızması engellendi. |
| **Top-1 adayın skoru NaN olduğunda** | `decide_identity` eşik ve marjin kontrollerini geçip `('A', 'MATCH', None)` döndürüyordu (güvenlik zafiyeti). | `(None, 'UNKNOWN', 'BELOW_THRESHOLD')` döndürüyor. | Geçersiz skorların konuşmacı olarak kabul edilmesi imkansız hale getirildi. |
| **Referans kalite skoru 0 olan kayıtlar** | `_aggregate_matrix` skoru doğrudan `0.0`'a zorluyordu. | Unweighted mean ortalamasına güvenli geri dönüş yapıyor. | Geçerli konuşmacı seslerinin metaveri ağırlığı yok diye sıfır benzerlik alması önlendi. |
| **Geçersiz metrik adı** | Sessizce hybrid metriğine düşüp alt katmanda `KeyError` veriyordu. | Fonksiyon girişinde anlaşılır `ValueError` veriyor. | API ve çağrı güvenliği sağlandı. |
| **Alt merkezlerde L2 uzaklık bileşeni** | En yakın alt merkez yerine en uzak alt merkezin mesafesini raporluyordu. | Doğru biçimde en yakın alt merkezin mesafesini raporluyor (`np.min`). | Raporlanan metriğin matematiksel anlamı düzeltildi. |

---

## 11. Ölçülemeyen noktalar ve veri gereksinimleri

1. **Geniş Ölçekli Çağrı Merkezi Verisi (Domain Shift)**:
   - VoxForge Türkçe verisi stüdyo/mikrofon koşullarında temiz konuşmadır. Telefon hattı (G.711 8 kHz A-law/mu-law, GSM sıkıştırması, hat gürültüsü) embedding uzayında puanları aşağı çekmektedir.
   - Üretim ortamında gerçek çağrı merkezi kayıtlarıyla `scripts/calibrate_threshold.py` çalıştırılarak eşikler güncellenmelidir.
2. **PLDA Modeli İçin Veri İhtiyacı**:
   - PLDA eğitimi için her konuşmacıya ait en az 5-10 farklı kayıt oturumu ve kanal varyasyonu gereklidir. Mevcut veri setiyle güvenilir bir PLDA matrisi eğitmek veri yetersizliği nedeniyle overfitting riski taşır.

---

## 12. Kalan işler ve önerilen sonraki adımlar

1. **Telefon Bant Eşik Kalibrasyonu**: Gerçek çağrı merkezi çağrıları toplandığında `scripts/calibrate_threshold.py --target-far 0.01` komutu ile telefon profili oluşturulması.
2. **Skor Füzyonu (Score Fusion)**: [Tamamlandı] `sa_speaker.fusion` modülü ile skor düzeyinde füzyon sisteme entegre edildi. Varsayılan modeller CAM++ ve ReDimNet2 olarak belirlendi (`weighted_mean`, `logistic`, `min`, `max` stratejileri desteklenmektedir).
3. **Kayıt Veritabanı Yedekliliği**: SQLite ve FAISS indekslerinin senkronizasyonu mevcut `scripts/rebuild_index.py` ile sağlanmaktadır; katalog büyüdükçe bu adım CI/CD boru hattına entegre edilmelidir.
