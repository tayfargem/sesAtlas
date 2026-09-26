# Konuşmacı özellikleri ve embedding modelleri

## “Konuşmacı karakteri” nasıl çıkarılıyor?

Bu projede elle seçilmiş perde, formant, yaş veya cinsiyet alanları çıkarılmaz. Sinir ağı,
eğitim sırasında aynı konuşmacı örneklerini yakın, farklı konuşmacıları uzak tutmayı öğrenir ve
dalga biçimini sabit uzunlukta bir **speaker embedding** vektörüne dönüştürür. Vektörün tek bir
bileşeni insan tarafından adlandırılabilir bir özelliğe karşılık gelmez; bilgi dağıtık ve
öğrenilmiş bir latent temsildir.

Embedding ağırlıklı olarak ses yolu/rezonans, perde davranışı, konuşma ritmi ve spektral-zamansal
örüntülerden yararlanabilir. Buna rağmen mikrofon, oda, codec, gürültü, hastalık, duygu ve
konuşulan dil de vektörü etkileyebilir. Bu nedenle sonuç “değişmez biyolojik parmak izi” değildir.

## Ortak adapter sözleşmesi

Her model `SpeakerEmbedder` arayüzünü uygular:

```python
embed(audio: np.ndarray, sample_rate: int) -> np.ndarray
embed_batch(audio: Sequence[np.ndarray], sample_rate: int) -> np.ndarray
dimension: int
model_key: str
```

Pipeline 16 kHz mono segment verir. Çıktı `float32` yapılır, gerçek boyut model çıktısından
okunur ve ortak `normalize_l2` yardımcısıyla birim norma çevrilir. Boyut kodda sabitlenmez.

## ReDimNet2-B2

- Resmi yerel PyTorch `torch.hub` girişi kullanılır.
- Bu projedeki checkpoint: `b2`, `train_type=lm`, VoxCeleb2 tabanlı ağırlık.
- ReDimNet2, 1D ve 2D yollar arasında boyut yeniden şekillendirme yaklaşımını zaman ekseni
  pooling ile genişletir; B2 doğruluk/hesap maliyeti dengesi için seçilmiştir.
- Resmi kaynak: [PalabraAI/ReDimNet2](https://github.com/PalabraAI/redimnet2)

## CAM++ / 3D-Speaker

- ModelScope `speaker_verification` pipeline'ı `output_emb=True` ile çağrılır.
- Checkpoint: `iic/speech_campplus_sv_zh-cn_16k-common`.
- CAM++ 3D-Speaker ekosistemindeki speaker verification modellerinden biridir. Resmi toolkit
  CAM++, ERes2Net, ECAPA-TDNN, ResNet ve diarization tarifleri de sunar.
- Resmi kaynak: [modelscope/3D-Speaker](https://github.com/modelscope/3D-Speaker)

## ECAPA-TDNN / SpeechBrain

- `EncoderClassifier.from_hparams` yalnız yerel cache ile ve ağ erişimi kapalı yüklenir.
- Checkpoint: `speechbrain/spkrec-ecapa-voxceleb`.
- ECAPA-TDNN; kanal attention, çok ölçekli temporal özellikler ve attentive statistics pooling
  ile TDNN speaker embedding yaklaşımını güçlendirir.
- Model kartı: [SpeechBrain ECAPA VoxCeleb](https://huggingface.co/speechbrain/spkrec-ecapa-voxceleb)

## Segmentlerden tek profil üretme

1. VAD veya diarization konuşma segmentlerini belirler.
2. `embedding.min_segment_seconds` altındaki segmentler atılır.
3. Her kullanılabilir segment ayrı embed edilir ve L2 normalize edilir.
4. `duration_weighted_centroid` seçiliyse uzun segment daha fazla ağırlık alır.
5. Ortalama centroid yeniden L2 normalize edilir.

Enrollment sırasında iki seviyeli birleştirme uygulanır: bir referans içindeki segmentler
süre-ağırlıklı, farklı referans dosyaları ise eşit ağırlıklı birleştirilir. Böylece tek uzun
referans bütün profili kontrol etmez.

## Çoklu model durumu: bugün ne var?

Mevcut uygulama ReDimNet2, CAM++ ve ECAPA'yı **aynı anda tek bir speaker vektörüne
birleştirmez**. Her modelin `model_key`, embedding boyutu, SQLite profili ve arama indeksi
ayrıdır. Benchmark aynı enrollment/test dosyalarını her model için izole geçici katalogda
çalıştırır. Model değiştirildiğinde o model için yeniden enrollment gerekir.

Bu ayrım önemlidir: CAM++ profiline ReDimNet2 sorgusu göndermek matematiksel ve anlamsal olarak
geçersizdir; boyut eşit olsa bile embedding uzayları aynı değildir.

## Çoklu-model alternatifleri

### 1. Skor düzeyinde fusion — önerilen ilk genişletme

Her model kendi profilinde cosine skoru üretir. Kalibrasyon setinde skorlar ortak ölçeğe
dönüştürülür ve ağırlıklı ortalama/lojistik regresyon ile birleştirilir.

```text
ReDimNet2 score ─┐
CAM++ score ─────┼─> kalibrasyon + ağırlıklı fusion ─> nihai karar
ECAPA score ─────┘
```

Avantajı, farklı embedding boyutlarını karıştırmaması ve model bazlı hatayı gözlemlemeye izin
vermesidir. Dezavantajı, üç modelin de enrollment ve inference maliyetini gerektirmesidir.

### 2. Embedding concatenation

Normalize vektörler birleştirilip tekrar normalize edilebilir. Ancak modellerin boyutları ve
varyansları farklı olduğundan PCA/whitening ve model ağırlıklandırması gerekir. Aksi halde büyük
boyutlu model skoru domine eder. Yeni birleşik profil türü ve baştan enrollment gerektirir.

### 3. Öğrenilmiş fusion

Same/different denemelerinden lojistik regresyon, küçük MLP veya PLDA-benzeri bir scorer
öğrenilebilir. En yüksek potansiyeli taşır fakat ayrı train/calibration/test bölünmesi, yeterli
konuşmacı çeşitliliği ve overfitting kontrolü gerekir.

### 4. Model routing

Telefon sesi, uzak mikrofon veya belirli dil/domain için en iyi model kalite sinyaline göre
seçilebilir. Hesabı azaltır; routing hatası yeni bir risk oluşturur.

## Gizlilik

Embedding ham ses değildir ama kişiyi eşleştirmek için tasarlanmış biyometrik temsildir. Bu
projede embedding, SQLite veritabanı, FAISS indeksi ve ham ses Git dışında tutulur. Üretimde
erişim kontrolü, şifreleme, saklama süresi ve silme politikası ayrıca tasarlanmalıdır.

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
