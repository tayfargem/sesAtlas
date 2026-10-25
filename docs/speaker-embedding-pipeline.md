# Konuşmacı Embedding Çıkarımı, Sentroid Oluşturma ve Sorgu Mimarisi

Status verified: 0.126.12 working tree (2026-10-25)

## 1. Genel Bakış ve Uçtan Uca Akış

SesAtlas konuşmacı tanıma sistemi; ham ses kaydından başlayıp nihai konuşmacı teşhis/doğrulama kararına kadar 5 temel aşamadan oluşan, modüler ve matematiksel olarak kanıtlanmış bir boru hattı (pipeline) üzerinde çalışır:

1. **Ses Ön İşleme ve Dilimleme (Audio Preprocessing & Segmentation)**: 16 kHz rasyonel polifaz resampling, genlik sınırlandırma, kanal ayrıştırma/crosstalk denetimi, VAD ve Diarization.
2. **Pencerelendirme ve Embedding Çıkarımı (Windowing & Embedder Inference)**: Kayan pencerelerin çıkarımı (3.0s pencere, 1.5s adım), derin sinir ağı çıkarımı (CAM++, ReDimNet2-B2, ECAPA-TDNN) ve L2 birim küre izdüşümü.
3. **Sentroid ve Alt Merkez Oluşturma (Centroid & Sub-Center Generation)**: Süre ağırlıklı küresel Fréchet ortalaması, 2 aşamalı (two-level) kalite ağırlıklı profil sentroidi ve varyasyonları koruyan k-bölütlemeli alt merkezler (sub-centers).
4. **Sorgu Kümesi ve İndeksleme (Query Representation & Indexing)**: `QueryEmbeddingSet` temsili, NumPy ve FAISS (Float IP + SimHash Binary) çift indeks mimarisi.
5. **İki Aşamalı Arama ve Eşleştirme (Two-Stage Retrieval & Evidence Reranking)**: Kaba aday havuzu filtreleme (Candidate Retrieval), ayrıntılı Top-M referans ağırlıklandırması (SNR, süre doygunluğu, VAD aktivitesi, clipping) ve açık küme (open-set) karar mekanizması.

```mermaid
flowchart TD
    A["Giriş Sesi (WAV/MP3/FLAC)"] --> B["AudioPreprocessor<br/>(16 kHz Resample, [-1, 1] Clip, Stereo/GSM Ayrıştırma)"]
    B --> C["VAD & Diarization<br/>(FireRedVAD / SileroVAD + sherpa-onnx)"]
    C --> D["extract_windows<br/>(3.0s Pencere, 1.5s Adım, Max 6 Pencere)"]
    D --> E["SpeakerEmbedder.embed_batch<br/>(CAM++ / ReDimNet2 / ECAPA-TDNN)"]
    E --> F["normalize_l2_batch<br/>(Birim Küre İzdüşümü ||e|| = 1.0)"]
    F --> G["aggregate_query_windows<br/>(QueryEmbeddingSet: Pencereler + Sorgu Sentroidi)"]
    
    subgraph Arama ve Karar ["Arama ve Karar Motoru (NumPy / FAISS)"]
        G --> H["1. Aşama: Candidate Retrieval<br/>(Top-K Referans & Top-K Sentroid İç Çarpımı)"]
        H --> I["Aday Konuşmacı Havuzu<br/>(Maksimum 100 Aday Konuşmacı)"]
        I --> J["2. Aşama: score_speaker Reranking<br/>(Pencere x Referans Matrisi, Top-M Ağırlıklı Ortalama)"]
        J --> K["Kanıt Birleştirme<br/>(0.75 x Referans + 0.25 x Sentroid/Sub-Center)"]
        K --> L["Açık Küme Karar Kuralı<br/>(Eşik >= threshold & Top1 - Top2 >= margin)"]
    end
    
    L --> M["Karar: MATCH (speaker_id) veya UNKNOWN"]
```

---

## 2. 1. Aşama: Ses Ön İşleme ve Dilimleme

Tüm modeller 16 kHz mono float32 PCM sinyali bekler. Ön işleme katmanı (`sa_core.audio.preprocessor.AudioPreprocessor`) ses verisini modele uygun hale getirir:

### 2.1. Rasyonel Polifaz Yeniden Örnekleme (Resampling)
- Giriş sinyali doğrudan `scipy.signal.resample_poly` kullanılarak rasyonel $up/down$ çarpanlarıyla filtrelenerek 16 kHz'e dönüştürülür.
- Yalnızca metaveri değiştirilmez; aliasing (örtüşme) engellenerek frekans spektrumu korunur.

### 2.2. Genlik Sınırlandırma (Clipping)
- Örnek genlikleri `np.clip(samples, -1.0, 1.0)` ile sınırlandırılır. Aşırı kırpılma oranı (`clipping_ratio`) hesaplanarak referans kalite puanına ceza olarak yansıtılır.

### 2.3. Kanal Ayrıştırma ve GSM Yönetimi
- **Stereo Çapraz Konuşma (Crosstalk) Analizi**: İki kanal arasındaki Pearson korelasyon katsayısı $|r| \ge 0.95$ ise kanallar mono olarak birleştirilir (`tied_channels`).
- **GSM Çağrı Kayıtları**: Dosya adındaki `gelen` (incoming) ve `giden` (outgoing) etiketlerine göre müşteri kanalı otomatik ayrıştırılır:
  - `gelen` $\to$ Kanal 0 (sol) müşteri, Kanal 1 çağrı merkezi.
  - `giden` $\to$ Kanal 1 (sağ) müşteri, Kanal 0 çağrı merkezi.

### 2.4. VAD ve Diarization
- **VAD (Voice Activity Detection)**: FireRedVAD veya SileroVAD kullanılarak insan konuşması içeren zaman dilimleri (`SpeechSegment(start, end)`) çıkarılır.
- **Minimum Süre Filtresi**: `embedding.min_segment_seconds` (varsayılan 1.0 s) altındaki parçalar elenir; konuşmacı dönüşleri kısa ise `stitch` ile 0.25 s ve üzeri parçalar birleştirilir.
- **Diarization**: Çok konuşmacılı kayıtlarda konuşmacı kümeleri ayrıştırılır ve VAD segmentleri ile kesişimleri alınır.

---

## 3. 2. Aşama: Pencerelendirme ve Model Çıkarımı

Ses dilimleri doğrudan tek parça olarak modele verilmez; konuşmacının zamansal akustik varyasyonunu yakalamak için pencereleme uygulanır (`sa_speaker.embedding.windowing`).

### 3.1. Kayan Pencereleme (Sliding Windowing)
- `window_seconds`: 3.0 saniye.
- `window_hop_seconds`: 1.5 saniye (%50 örtüşme).
- `max_windows`: 6 adet (sorgu başına en fazla 6 pencere seçilir; pencere sayısı fazlaysa `np.linspace` ile zaman ekseninde eşit dağılımlı 6 pencere örneklenir).
- Segment süresi 3.0 saniyeden kısa ancak 1.0 saniyeden uzunsa pencere doğrudan segment boyutunda alınır.
- Tüm segmentler kısa ise (örneğin çağrı merkezi onay sözcükleri "evet", "tamam"), $\ge 0.25$ s segmentler birbirine uç uca eklenerek (stitching) en az 0.5 s'lik geçerli pencere üretilir.

### 3.2. Derin Öğrenme Modeli Çıkarımı (Inference)
Tüm modeller `SpeakerEmbedder` soyut arayüzünü uygular (`sa_speaker.embedding.base`):

```python
embed(audio: np.ndarray, sample_rate: int) -> np.ndarray
embed_batch(audio: Sequence[np.ndarray], sample_rate: int) -> np.ndarray
dimension: int  # 192
model_key: str
```

Desteklenen Modeller:
- **CAM++ (`campplus_3dspeaker_16k`)**: Varsayılan model. Context-Aware Masking ve Time-Delay Pooling mimarisi. Düşük gecikme, Türkçe testlerinde yüksek ayrım gücü (%0.32 EER).
- **ReDimNet2-B2 (`redimnet2_b2`)**: 1D-2D boyut dönüştürme ve ConvNeXt blokları. Pareto optimal hız/doğruluk dengesi.
- **ECAPA-TDNN (`ecapa_speechbrain_voxceleb`)**: Channel Attention ve çok ölçekli temporal öznitelikler. Endüstri standardı referans model.

> [!IMPORTANT]
> **Model Ayrımı İlkesi**: Her modelin ürettiği vektör uzayı tamamen farklıdır. Bir modelin ürettiği embedding başka bir modelin referanslarıyla veya indeksleriyle kesinlikle karşılaştırılamaz (`model_key` denetimi yapılır).

### 3.3. L2 Birim Küre İzdüşümü (Unit Norm Normalization)
Modelden çıkan ham tensör `float32` tipine dönüştürülür ve `sa_core.utils.normalization.normalize_l2_batch` fonksiyonundan geçirilir:

$$\mathbf{e}_{\text{norm}} = \frac{\mathbf{e}}{\|\mathbf{e}\|_2 + \epsilon}, \quad \|\mathbf{e}\|_2 = \sqrt{\sum_{i=1}^d e_i^2}, \quad \epsilon = 10^{-12}$$

Sayısal Güvenlik Korumaları:
- Girdide `NaN` veya `Inf` bulunması durumunda işlem anında `ValueError` ile durdurulur.
- Normu $\le \epsilon$ olan sıfır vektörleri reddedilir.
- Sonuçta elde edilen her vektörün Öklid uzunluğu kesin olarak $\|\mathbf{e}\|_2 = 1.0 \pm 10^{-6}$ olur.

### 3.4. Literatür Analizi: İdeal Embedding Süresi ve Model Bazlı Pencereleme Stratejileri
Konuşmacı tanıma ve doğrulama literatüründe (VoxSRC, CNCeleb, NIST SRE), ses süresi ve pencereleme stratejisi başarım (EER / minDCF) üzerinde doğrudan belirleyicidir.

#### 3.4.1. Süre Karakteristiği ve "Sweet Spot"
- **Kısa Süre Sorunu (< 1.0 – 1.5 sn)**: EER hızla yükselir. Kısa parçalarda fonetik içerik kimliği baskılar ve istatistiksel havuzlama (pooling) varyansı doğru kestiremez.
- **Altın Standart ("Sweet Spot" 2.5 – 3.5 sn, özellikle 3.0 sn)**: Modeller ~2.0–3.0 sn ile eğitilir; 3.0 sn fonetik varyansı yakalayıp havuzlamayı stabilize ederek en düşük EER'yi üretir.
- **Doyum ve Parçalama İlkesi (> 5.0 sn)**: Sesi tek parça 5–10 sn beslemek marjinal fayda sağlar ve bulanıklık yaratır. 3.0 sn pencerelere bölüp süre ağırlıklı merkez almak en düşük EER'yi verir.

#### 3.4.2. Model Bazında İdeal Pencere ve Adım (Hop) Süreleri
| Model | Mimari Özelliği | İdeal Pencere | İdeal Hop (% Örtüşme) | Min. Süre Eşiği |
| :--- | :--- | :--- | :--- | :--- |
| **CAM++** | D-TDNN + Context-Aware Masking; kısa dönüşlere en dirençli yapı | **2.5 – 3.0 sn** | **1.0 – 1.5 sn (%50)** | **0.8 – 1.0 sn** |
| **ECAPA-TDNN** | Channel-dependent Attentive Statistics Pooling (ASP) | **3.0 sn** | **1.5 sn (%50)** | **1.2 – 1.5 sn** |
| **ReDimNet2 (B0–B6)** | 1D/2D CNN hibrit blokları, yüksek hesaplama verimliliği | **2.0 – 3.0 sn** | **1.0 – 1.5 sn (%50)** | **1.0 sn** |
| **PyAnnote (Diarization)** | SincNet / yerel zaman çözünürlüğü odaklı konuşmacı ayrımı | **1.5 – 2.0 sn** | **0.25 – 0.5 sn (%75)** | **0.5 sn** |

#### 3.4.3. Kullanım Senaryosuna Göre Pencereleme Kriterleri
- **Kayıt (Enrollment)**: Profil için toplam en az 10–30 sn VAD konuşması gerekir. 3.0 sn pencere ve 1.5 sn hop ile süre ağırlıklı küresel Fréchet ortalaması (`duration_weighted_centroid`) alınır.
- **Doğrulama / Teşhis (Verification / Identification)**: 3.0 sn pencere, 1.5 sn hop, en fazla 6 pencere (`max_query_windows: 6`) ve min. 1.0 sn segment süresi kullanılır.
- **Konuşmacı Günlükleme (Diarization)**: Konuşmacı değişim sınırlarını kaçırmamak adına pencereler 1.5–2.0 sn, hop ise 0.25–0.5 sn olarak seçilir.
- **Kısa Yanıt Fallback (< 1.0 sn)**: Çağrı merkezi kısa onayları ("evet", "tamam") tekil elenir; VAD onaylı $\ge 0.25$ sn parçalar birleştirilerek (stitching) $\ge 0.5$ sn'ye tamamlanır.

---

## 4. 3. Aşama: Sentroid ve Alt Merkez Oluşturma Mekanizmaları

Tekil pencerelerin veya ses kayıtlarının konuşmacıyı temsil eden tek bir imzaya dönüştürülmesi için küresel ortalama (Fréchet mean) ve alt merkez (sub-center) algoritmaları kullanılır.

### 4.1. Süre Ağırlıklı Küresel Ortalama (Spherical Fréchet Mean)
Birim küre üzerindeki embedding vektörleri $\mathbf{e}_i$ ve bu vektörlere karşılık gelen konuşma süreleri $d_i$ için ağırlıklı küresel merkez (`sa_speaker.enrollment.centroids.aggregate_embeddings`):

$$\mathbf{c}_{\text{raw}} = \frac{\sum_{i=1}^K d_i \mathbf{e}_i}{\sum_{i=1}^K d_i}, \quad \mathbf{c} = \frac{\mathbf{c}_{\text{raw}}}{\|\mathbf{c}_{\text{raw}}\|_2}$$

- Uzun süreli konuşma pencereleri daha yüksek bilgi taşıdığı için kısa pencerelere kıyasla orantılı olarak daha yüksek ağırlık alır.
- Ham ağırlıklı ortalama $\mathbf{c}_{\text{raw}}$ birim kürenin içine düşer; son adımdaki L2 normalizasyonu ile vektör yeniden birim küre yüzeyine izdüşürülür.

### 4.2. İki Aşamalı (Two-Level) Profil Sentroidi
Kayıt (Enrollment) sırasında bir konuşmacıya ait birden fazla referans dosya bulunduğunda sentroid iki aşamada hesaplanır:

1. **1. Aşama (Dosya İçi)**: Bir referans ses dosyasındaki tüm segment embedding'leri süre ağırlıkları ile birleştirilerek o dosyanın referans sentroidi $\mathbf{r}_k$ üretilir.
2. **2. Aşama (Dosyalar Arası)**: Farklı referans dosyalarının sentroidleri, her dosyanın **kalite puanı** ($q_k$) ile ağırlıklandırılarak birleştirilir:

$$\mathbf{p}_{\text{raw}} = \frac{\sum_{k=1}^N q_k \mathbf{r}_k}{\sum_{k=1}^N q_k}, \quad \mathbf{p} = \frac{\mathbf{p}_{\text{raw}}}{\|\mathbf{p}_{\text{raw}}\|_2}$$

Bu sayede çok uzun fakat gürültülü/düşük kaliteli bir telefon kaydının, temiz ve yüksek kaliteli kısa bir kaydı ezmesi engellenir.

### 4.3. Çok Modlu Alt Merkezler (Sub-Center Profiling)
`enrollment.aggregation = sub_center` modu seçildiğinde, tek bir merkez yerine konuşmacının farklı akustik varyasyonlarını (farklı mikrofon, oda akustiği, telefon kanalı veya duygu durumu) temsil eden en fazla $K = \text{max\_sub\_centers}$ (varsayılan 3) alt merkez üretilir (`generate_sub_centers`):

1. **En Uzak Çift (Farthest-Pair) Bölütleme**:
   - Referanslar arası kosinüs mesafesi matrisi hesaplanır.
   - En büyük çapa (diameter: $1 - \min(\cos)$) sahip küme bulunur.
   - Çap $\ge \text{sub\_center\_split\_threshold}$ (varsayılan 0.15) ve küme eleman sayısı $\ge 2$ olduğu sürece küme en uzak iki çekirdek referans seçilerek ikiye bölünür.
   - Kalan referanslar en yakın çekirdeğe atanır.
2. **Alt Merkezlerin Hesaplanması**:
   - Her alt küme kendi içinde süre ağırlıklı ortalaması alınarak L2 normalize edilir:
   $$\mathbf{s}_j = \text{normalize\_l2}\left( \frac{\sum_{m \in C_j} d_m \mathbf{e}_m}{\sum_{m \in C_j} d_m} \right)$$
3. **Güvenli Geri Dönüş (Fallback)**: Referanslar yeterince ayrışmıyorsa (örneğin hepsi aynı stüdyo kaydıysa), yapay olarak bölünmez ve tek bir merkeze geri dönülür.
4. **İndekslenme**: Alt merkezler veritabanında `speaker_sub_centers` tablosunda ve FAISS indeksinde negatif ID'lerle (`-(internal_id * 16) - sub_index - 1`) saklanır.

---

## 5. 4. Aşama: Sorgu Kümesi ve İndeksleme Yapısı

Sorgu aşamasında `sa_speaker.embedding.windowing.embedding_windows` çağrısı bir `QueryEmbeddingSet` nesnesi üretir:

```python
@dataclass(slots=True)
class QueryEmbeddingSet:
    centroid: np.ndarray  # (192,) L2 normalize sorgu sentroidi
    windows: np.ndarray  # (W, 192) L2 normalize pencere matrisi
    weights: np.ndarray  # (W,) her pencerenin süre ağırlığı
```

### 5.1. Arama Motoru Backend'leri
Sistem iki farklı arama backend'i sunar (`sa_speaker.search`):

| Özellik | `NumPySearchBackend` | `FaissSearchBackend` |
|---|---|---|
| **Kullanım Amacı** | Küçük ve orta ölçekli kataloglar, sıfır harici C++ bağımlılığı, Windows CPU | Büyük kurumsal kataloglar (on binlerce konuşmacı), düşük gecikme |
| **İndeks Mimarisi** | Bellek içi NumPy matrisleri | Disk destekli atomic FAISS indeksleri + SQLite eşleme |
| **Float İndeksi** | BLAS GEMM (`matrix @ query.T`) | `IndexFlatIP` (Exact Cosine) veya `IndexIVFFlat` / `IndexHNSWFlat` |
| **Binary İndeksi** | Bitwise XOR + Popcount tablosu | `IndexBinaryFlat` (256-bit SimHash) |
| **Centroid İndeksi** | Matris sütunları | Ayrı `.centroids` ve `.centroids.binary` dosyaları |

### 5.2. SimHash 256-Bit Binary İzdüşüm
Kosinüs benzerliğine ek olarak, her embedding sabit tohumlu (`seed: 1701`) $256 \times 192$ boyutlu rastgele Gauss hiperdüzlem matrisi $\mathbf{W}$ üzerine izdüşürülür (`sa_speaker.matching.simhash_codes`):

$$b_j(\mathbf{x}) = \mathbb{I}(\mathbf{x} \cdot \mathbf{w}_j \ge 0), \quad j \in \{1, \dots, 256\}$$

- Vektörler 256 bitlik (32 bayt) kompakt ikili dizilere paketlenir (`np.packbits`).
- Popcount ile Hamming mesafesi $d_H$ hesaplanır.
- Hamming Benzerliği: $s_{\text{hamming}} = 1 - \frac{d_H}{256} \in [0.0, 1.0]$.

### 5.3. Benzerlik Metrikleri
- **Cosine (Varsayılan Çekirdek)**: $s_{\text{cosine}} = \mathbf{q} \cdot \mathbf{r} \in [-1.0, 1.0]$.
- **L2 Similarity**: $s_{L2} = 1 - \frac{\|\mathbf{q} - \mathbf{r}\|_2}{2} = 1 - \frac{\sqrt{2 - 2\cos}}{2} \in [0.0, 1.0]$.
- **Hamming**: $s_{\text{hamming}} \in [0.0, 1.0]$.
- **Hybrid (Arama Varsayılanı)**:
  $$s_{\text{hybrid}} = 0.8 \cdot \left(\frac{\cos + 1.0}{2.0}\right) + 0.2 \cdot s_{\text{hamming}}$$

---

## 6. 5. Aşama: İki Kademeli Arama, Skorlama ve Karar Mekanizması

Büyük konuşmacı kataloglarında tüm pencerelerin tüm referanslarla tek tek ayrıntılı skorlanması yüksek hesaplama maliyeti doğurur. Bu nedenle iki kademeli hiyerarşik arama uygulanır.

```mermaid
sequenceDiagram
    participant Facade as SpeakerEngine
    participant Backend as SearchBackend (NumPy / FAISS)
    participant Matching as Matching Core (score_speaker)
    participant Decision as decide_identity

    Facade->>Backend: search(query, limit=5, metric="hybrid")
    Note over Backend: 1. Kademe: Candidate Retrieval
    Backend->>Backend: Float & Binary Index Arama (Top-K Ref & Centroid)
    Backend->>Backend: w_ref * Ref_Skor + w_cen * Cen_Skor
    Backend-->>Facade: En iyi aday konuşmacılar (Maksimum 100)
    
    Note over Facade,Matching: 2. Kademe: Evidence Reranking
    loop Her Aday Konuşmacı İçin
        Facade->>Matching: score_speaker(query, profile_centroid, references, sub_centers)
        Matching->>Matching: Pencere x Referans Benzerlik Matrisi
        Matching->>Matching: Top-M Referans Seçimi & Kalite Ağırlıklandırması
        Matching->>Matching: Centroid / Sub-Center Maksimum Kanıtı
        Matching-->>Facade: SpeakerScore(score, ref_evidence, cen_evidence)
    end
    
    Facade->>Decision: decide_identity(candidates, threshold, min_margin)
    Decision-->>Facade: Karar: MATCH(speaker_id) veya UNKNOWN
```

### 6.1. 1. Kademe: Kaba Aday Havuzu Filtreleme (Candidate Retrieval)
`_candidate_speakers` fonksiyonu katalogdaki binlerce konuşmacı arasından en olası adayları hızla seçer:
1. `search.reference_top_k` (varsayılan 200) adet en yakın referans vektörü çekilir.
2. `search.centroid_top_k` (varsayılan 50) adet en yakın konuşmacı sentroidi/alt-merkezi çekilir.
3. Her konuşmacı için aday skoru hesaplanır:
   $$S_{\text{cand}} = w_{\text{ref}} \cdot \bar{S}_{\text{ref}} + w_{\text{cen}} \cdot S_{\text{cen}} \quad (w_{\text{ref}} = 0.75, \; w_{\text{cen}} = 0.25)$$
4. Adaylar puana göre sıralanır ve en fazla `search.max_candidate_speakers` (varsayılan 100) konuşmacı ikinci aşamaya aktarılır.

### 6.2. 2. Kademe: Kanıt Yeniden Derecelendirmesi (`score_speaker`)
Filtrelenen her aday konuşmacı için tam pencereli detaylı skorlama çalıştırılır (`sa_speaker.matching.score_speaker`):

1. **Pencere $\times$ Referans Matrisi**: Sorgunun $W$ penceresi ile adayın $R$ referansı arasında $W \times R$ benzerlik matrisi hesaplanır.
2. **Top-M Referans Seçimi**: Her sorgu penceresi için en yüksek skora sahip ilk $M = \text{rerank\_top\_m}$ (varsayılan 3) referans seçilir (`np.argpartition`).
3. **Gelişmiş Referans Kalite Faktörleri**:
   $$q_r = \text{quality\_score}_r \times \min\left(\frac{d_r}{D_{\text{sat}}}, 1.0\right) \times (1 - \text{clipping}_r) \times \text{vad\_factor}_r \times \text{snr\_factor}_r$$
   - $D_{\text{sat}}$: Süre doygunluk eşiği (`duration_saturation_seconds: 10.0s`).
   - $\text{vad\_factor}$: Konuşma aktivite oranı faktörü (`vad_activity_weight`).
   - $\text{snr\_factor}$: Sinyal-gürültü oranı sigmoid doygunluğu (`snr_saturation_db: 20.0 dB`).
4. **Referans Kanıtı ($S_{\text{ref}}$)**: Seçilen Top-M referanslar kalite faktörleriyle ağırlıklandırılarak pencere ortalamaları, ardından pencereler de kendi süre ağırlıklarıyla birleştirilir.
5. **Sentroid Kanıtı ($S_{\text{cen}}$)**:
   - Tek sentroid modunda: Sorgu sentroidi ile profil sentroidi benzerliği.
   - Alt merkez (sub-center) modunda: Ana sentroid ve tüm alt merkezler skorlanır, en yüksek skor seçilir:
     $$S_{\text{cen}} = \max\left(S_{\text{profile\_centroid}}, \max_{j} S_{\text{sub\_center}_j}\right)$$
6. **Nihai Skor**:
   $$S_{\text{final}} = w_{\text{ref}} \cdot S_{\text{ref}} + w_{\text{cen}} \cdot S_{\text{cen}} \quad (0.75 \cdot S_{\text{ref}} + 0.25 \cdot S_{\text{cen}})$$

### 6.3. Açık Küme (Open-Set) Karar Kuralları
Skorlanan adaylar `sa_speaker.identification.decide_identity` fonksiyonunda değerlendirilir:

- **1:1 Doğrulama (Verification)**:
  $$\text{Karar} = \begin{cases} \text{ACCEPT}, & S \ge \text{threshold}_{\text{ver}} \\ \text{REJECT}, & S < \text{threshold}_{\text{ver}} \end{cases}$$

- **1:N Teşhis (Identification - Açık Küme)**:
  En yüksek skora sahip aday $A_1$ (skor $S_1$) ve ikinci aday $A_2$ (skor $S_2$):
  $$\text{Karar} = \begin{cases} \text{MATCH} \; (A_1), & S_1 \ge \text{threshold}_{\text{id}} \quad \text{ve} \quad (S_1 - S_2) \ge \text{min\_top1\_top2\_margin} \\ \text{UNKNOWN (BELOW\_THRESHOLD)}, & S_1 < \text{threshold}_{\text{id}} \\ \text{UNKNOWN (INSUFFICIENT\_MARGIN)}, & (S_1 - S_2) < \text{min\_top1\_top2\_margin} \end{cases}$$

> [!NOTE]
> Sayısal kararlılık kuralı olarak, eğer $S_1$ veya $S_2$ skoru `NaN` veya sonsuz (`not np.isfinite`) ise sistem sessizce kabul üretmez; anında `UNKNOWN` kararına düşer.

### 6.4. Skor Düzeyinde Çoklu Model Füzyonu (Score-Level Fusion)
Farklı mimarilere sahip modellerin (CAM++ ve ReDimNet2) latent uzayları birbirine uyumsuz olduğundan vektör birleştirmesi yerine skor düzeyinde füzyon uygulanır (`sa_speaker.fusion`):

- **Varsayılan Modeller**: CAM++ (`campplus`) ve ReDimNet2 (`redimnet2`).
- **Ağırlıklar**: Eşit ağırlıklandırma (`weights: {campplus: 0.5, redimnet2: 0.5}`).
- **Füzyon Metotları**:
  - `weighted_mean` (varsayılan): $S_{\text{fused}} = \sum_m w_m \cdot S_m$.
  - `logistic`: $S_{\text{fused}} = \sigma(\beta_0 + \sum_m \beta_m \cdot S_m)$.
  - `min` / `max`: Muhafazakar ($\min$) veya iyimser ($\max$) skorlama.
- **İndeks Yalıtımı**: Her model için ayrı FAISS indeksi (`index_{model_key}.faiss`) tutularak boyut ve uzay çakışmaları engellenir.

---

## 7. Temel Parametreler ve Kod İçi Karşılıkları

Aşağıdaki tablo, boru hattının tüm aşamalarındaki yapılandırma parametrelerini ve kaynak kod referanslarını özetler:

| Aşama | Parametre / Alan | Varsayılan | İlgili Kod Modülü | Açıklama |
|---|---|---|---|---|
| **Ön İşleme** | `audio.target_sample_rate` | 16000 | `sa_core.audio.preprocessor` | Polifaz resampling hedef frekansı (Hz) |
| **VAD** | `embedding.min_segment_seconds` | 1.0 s | `sa_core.vad`, `sa_speaker.engine` | Bu süreden kısa konuşma segmentleri elenir |
| **Pencerelendirme** | `embedding.window_seconds` | 3.0 s | `sa_speaker.embedding.windowing` | Analiz pencere uzunluğu |
| **Pencerelendirme** | `embedding.window_hop_seconds` | 1.5 s | `sa_speaker.embedding.windowing` | Pencereler arası kaydırma adımı |
| **Pencerelendirme** | `embedding.max_query_windows` | 6 | `sa_speaker.embedding.windowing` | Sorgu başına azami pencere sayısı |
| **Normalizasyon** | `epsilon` | $10^{-12}$ | `sa_core.utils.normalization` | Sıfıra bölme ve L2 birim norm güvenlik payı |
| **Alt Merkez** | `enrollment.max_sub_centers` | 3 | `sa_speaker.enrollment.centroids` | Konuşmacı başına azami akustik alt merkez sayısı |
| **Alt Merkez** | `enrollment.sub_center_split_threshold` | 0.15 | `sa_speaker.enrollment.centroids` | Alt merkez kümeleme bölünme çapı eşiği |
| **Aday Arama** | `search.reference_top_k` | 200 | `sa_speaker.search.base` | 1. kademede taranacak en yakın referans sayısı |
| **Aday Arama** | `search.centroid_top_k` | 50 | `sa_speaker.search.base` | 1. kademede taranacak en yakın sentroid sayısı |
| **Aday Arama** | `search.max_candidate_speakers` | 100 | `sa_speaker.search.base` | 2. kademeye aktarılacak azami aday konuşmacı tavanı |
| **Yeniden Sıralama** | `search.rerank_top_m` | 3 | `sa_speaker.matching` | Pencere başına ağırlıklandırılacak en iyi referans sayısı |
| **Kanıt Dengesi** | `search.reference_evidence_weight` | 0.75 | `sa_speaker.matching` | Nihai skorda referans kanıtı ağırlığı ($w_{\text{ref}}$) |
| **Kanıt Dengesi** | `search.centroid_evidence_weight` | 0.25 | `sa_speaker.matching` | Nihai skorda sentroid/sub-center ağırlığı ($w_{\text{cen}}$) |
| **Metrik** | `search.hybrid.cosine_weight` | 0.8 | `sa_speaker.matching` | Hibrit metrikte kosinüs bileşeni ağırlığı |
| **Metrik** | `search.hybrid.hamming_weight` | 0.2 | `sa_speaker.matching` | Hibrit metrikte SimHash 256-bit Hamming ağırlığı |
| **Karar** | `identification.threshold` | 0.70 | `sa_speaker.identification` | Açık küme teşhis kabul eşiği |
| **Karar** | `identification.min_top1_top2_margin` | 0.05 | `sa_speaker.identification` | Top-1 ile Top-2 arasındaki asgari güvenlik marjı |
| **Karar** | `verification.threshold` | 0.54 | `sa_speaker.identification` | 1:1 doğrulama kabul eşiği |
| **Skor Füzyonu** | `fusion.enabled` | `false` | `sa_speaker.fusion` | Çoklu model skor füzyonunu etkinleştirme bayrağı |
| **Skor Füzyonu** | `fusion.method` | `weighted_mean` | `sa_speaker.fusion` | Füzyon yöntemi (`weighted_mean`, `logistic`, `min`, `max`) |
| **Skor Füzyonu** | `fusion.models` | `[campplus, redimnet2]` | `sa_speaker.fusion` | Füzyona dahil edilecek varsayılan modeller |
| **Skor Füzyonu** | `fusion.weights` | `{campplus: 0.5, redimnet2: 0.5}` | `sa_speaker.fusion` | Model skor ağırlıkları |
