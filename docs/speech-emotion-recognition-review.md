# Speech Emotion Recognition (SER) — Literatür, Benchmark ve Bilimsel Doğrulama Raporu

Status verified: 0.126.12 working tree (2026-10-23)

## 1. Executive Summary

SesAtlas bünyesinde yer alan konuşma duygu analizi (Speech Emotion Recognition - SER) alt sistemi (`sa_emotion`), gelen ses akışından akustik temelli duygu durumunu ve buna bağlı genel duygu yönelimini (sentiment) pencereleme tekniğiyle kestirmektedir. Bu rapor, konuşmacı tanıma, speaker embedding ve diarization bileşenlerini tamamen kapsam dışında bırakarak; yalnızca duygu analizi mimarisini, matematiksel ve akustik ön işlem adımlarını, literatür temellerini, referans veri setlerini ve bilimsel benchmark doğrulama çerçevesini incelemektedir.

### Temel Tespitler ve Bulgular:
1. **Model ve Ağırlık Gerçeği:** Sistem, Alibaba DAMO Academy / FunASR tabanlı **Emotion2Vec+** mimarisini (`emotion2vec_plus_base` ~90M parametre ve `emotion2vec_plus_large` ~300M parametre) kullanmaktadır. Kod tabanındaki `EMOTION_LABELS` kümesinde 9 sınıf tanımlanmış olmasına karşın (`angry`, `disgusted`, `fearful`, `happy`, `neutral`, `other`, `sad`, `surprised`, `unknown`), indirilen ve aktif kullanılan FunASR model kontrol noktalarının (`tokens.txt`) yalnızca 5 aktif jeton (`angry`, `happy`, `neutral`, `sad`, `<unk>`) ürettiği doğrulanmıştır. `disgusted` ve `fearful` sınıfları sıfır geri çağırma (recall = 0.0) değerine sahiptir ve model katmanında desteklenmemektedir.
2. **Ön İşleme ve Akustik Sınırlar:** Model kesin olarak 16.000 Hz örnekleme frekansında tek kanal (mono) float32 sinyal beklemektedir (`_prepare_audio`). Çok kanallı girişler kanal ekseninde ortalanarak (`np.mean`) savunmacı şekilde mono sinyale dönüştürülmektedir. Kayan pencereleme (10 sn pencere, 5 sn adım) ve VAD kesişimi üzerinden asgari konuşma süresi (1.0 sn) denetlenmektedir.
3. **Mevcut Doğrulama Durumu:** Projedeki CREMA-D 36 örnekli test manifesti (`data/ser-smoke/manifest.csv`), iki aktör ve üç koşul (clean, G.711 A-law, G.711 mu-law) içeren bir telekomünikasyon kodek duman testidir (smoke test); akademik veya üretim başarım iddiası taşımamaktadır.
4. **Dil ve Kültür Açığı:** Model, İngilizce ve Çince ağırlıklı pseudo-labeled verilerle (Base: 4.788 saat, Large: 42.526 saat) eğitilmiştir. Türkçe konuşma verisiyle hiçbir ince ayar (fine-tuning) yapılmamıştır. Yüksek uyarılma (arousal) özellikleri evrensel akustik benzerlikler gösterse de, Türkçenin eklemeli yapısı, soru vurguları ve prozodik dinamikleri nedeniyle sıfır-atış (zero-shot) kestirimlerde ciddi alan kayması (domain shift) bulunmaktadır.
5. **Bilimsel Çıkarım İlkesi:** Akustik duygu analizi, konuşmacının "içsel psikolojik gerçeğini" veya "niyetini" ölçemez. Yalnızca dış dinleyiciler ve anotatörler tarafından akustik yüzey özelliklerinden (F0, enerji, spektral dağılım) algılanan duygulanım ifadesini modeller.

---

## 2. Mevcut Mimarinin Teknik İncelemesi

Aşağıdaki mimari şema ve tespitler, projedeki `src/sa_emotion/`, `src/sa_app/benchmark/emotion.py` ve `src/sa_app/orchestration/emotion_factory.py` kaynak kodlarından doğrulanmıştır.

```
[Audio Input / Live Stream / REST API]
                  │
                  ▼
   [sa_app.orchestration.emotion_factory]  <-- Injects AudioPreprocessor, VAD, Diarizer
                  │
                  ▼
    [sa_emotion.EmotionAnalysisService]
         │                     │
         ▼                     ▼
[Audio Windowing (10s/5s)]  [VAD Speech Segmentation]
         │                     │
         └──────────┬──────────┘
                    ▼
       [Active Speech Extraction]
                    │
                    ▼
     [sa_emotion.base.EmotionAnalyzer]
            /               \
           ▼                 ▼
[Emotion2VecEmotionAnalyzer] [DeterministicFakeEmotionAnalyzer]
   (FunASR / PyTorch)           (Spectral Centroid FFT)
           │
           ▼
[normalize_scores() -> summarize_scores()]
           │
           ▼
[EmotionTrackResult & EmotionAnalysisResult]
```

### 2.1. Bileşenler ve Görev Dağılımı
- **Host Orkestrasyonu (`src/sa_app/orchestration/emotion_factory.py`):** Dondurulmuş konfigürasyonu okur (`EmotionConfig`, `AudioConfig`, `VadConfig`, `DiarizationConfig`). `sa_emotion.EmotionAnalysisService` sınıfına VAD (`create_vad`) ve Diarizer (`create_diarizer`) bağımlılıklarını enjekte eder.
- **Etki Alanı Servisi (`src/sa_emotion/service.py`):** `EmotionAnalysisService.analyze_audio()` metodu; ses ön işleme, kanal ayrıştırma, VAD konuşma segmenti kesişimi (`_intersections`), kayan pencere sınırlarının belirlenmesi (`window_bounds`), toplu çıkarım (batch inference) ve iz bazlı zaman ağırlıklı toplulaştırmayı yönetir.
- **Model Uyarlayıcıları (`src/sa_emotion/emotion2vec.py` & `src/sa_emotion/fake.py`):**
  - `Emotion2VecEmotionAnalyzer`: FunASR `AutoModel` motorunu thread-safe kilitler altında (`_load_lock`, `_inference_lock`) yükler. `.generate(input=samples, granularity="utterance", extract_embedding=False)` çağrısıyla model çıkarımını gerçekleştirir.
  - `DeterministicFakeEmotionAnalyzer`: FFT spektral ağırlık merkezi (spectral centroid) hesaplayan, harici ağırlık ve PyTorch gerektirmeyen deterministik test motorudur.

### 2.2. Ses Ön İşleme, Örnekleme ve Boyutlar
- **Örnekleme Hızı (Sample Rate):** Model kesin olarak **16.000 Hz** mono ses bekler. `Emotion2VecEmotionAnalyzer.predict()` içinde `sample_rate != 16_000` durumunda `EmotionAnalysisError` fırlatılır. Giriş dosyaları `sa_core.audio.AudioPreprocessor` tarafından polifaz filtreleme ile 16 kHz'e dönüştürülür.
- **Kanal İndirgeme ve Tensör Biçimi:** `_prepare_audio()` fonksiyonunda çok kanallı girişler kanal ekseni boyunca ortalanarak (`np.mean`) mono sinyale indirgenir; 1-D float32 diziye açılır ve sonluluk kontrolü (`np.all(np.isfinite(samples))`) yapılır. Genlik $[-1.0, 1.0]$ aralığındadır.

### 2.3. Pencereleme ve Segmentasyon
- **Kayan Pencere:** `EmotionConfig.window_seconds = 10.0` sn ve `hop_seconds = 5.0` sn (%50 örtüşme). `window_bounds()` fonksiyonu pencere başlangıçlarını belirler. Süre pencere boyutunun tam katı değilse, son konuşma parçalarını kaçırmamak için kuyruk penceresi eklenir.
- **VAD Kesişimi ve Minimum Konuşma Süresi:** Pencere aralığındaki VAD konuşma parçaları dilimlenip birleştirilir. Aktif konuşma süresi `min_speech_seconds = 1.0` sn altında kalan pencereler çıkarıma gönderilmez, `status="insufficient_speech"` olarak işaretlenir.

### 2.4. Sınıf Kümesi ve Çıktı Normalizasyonu
- **Sistem Sınıfları:** `EMOTION_LABELS = ("angry", "disgusted", "fearful", "happy", "neutral", "other", "sad", "surprised", "unknown")`.
- **Checkpoint Kısıtı:** İndirilen `emotion2vec_plus_base` ve `emotion2vec_plus_large` modellerinin `tokens.txt` dosyasında yalnızca `0: 生气/angry`, `1: unuse_0`, `2: unuse_1`, `3: 开心/happy`, `4: 中立/neutral`, `5: unuse_2`, `6: 难过/sad`, `7: unuse_3`, `8: <unk>` jetonları yer almaktadır. `normalize_scores()` fonksiyonu bu çıktıları 9 sınıfa dağıtırken kullanılmayan jetonları `unknown`'a haritalar; bu sebeple `disgusted` ve `fearful` sınıfları model seviyesinde 0 olasılık almaktadır.

### 2.5. Olasılık Skoru, Eşikleme ve Sentiment Projeksiyonu
- **Softmax ve Normalizasyon:** FunASR dahili Softmax çıktıları üretir. `normalize_scores()` bu olasılıkları 9 sınıf üzerinde yeniden 1.0 toplamına normalize eder.
- **Eşikleme ve Düz Dağılım:** `summarize_scores()` fonksiyonunda maksimum ve minimum olasılık farkı $10^{-6}$ altındaysa dağılım düz kabul edilerek dominant duygu `unknown` yapılır. `confidence_threshold` (varsayılan: 0.0) üzerinde olmayan tahminler de `unknown` ve `uncertain` olarak bastırılır.
- **Akustik Sentiment:**
  - Positive: `happy`
  - Negative: `angry`, `disgusted`, `fearful`, `sad`
  - Neutral: `neutral`
  - Uncertain: `surprised`, `other`, `unknown`

### 2.6. Zamansal Birleştirme (Track Aggregation)
- Bir izdeki genel duygu skoru, pencerelerin aktif konuşma süreleri ($w_i$) ile ağırlıklandırılmış olasılık ortalaması ile belirlenir: $\bar{p}_e = \frac{\sum w_i p_{i,e}}{\sum w_i}$.
- Akut öfke patlamalarının uzun nötr görüşmeler içinde silinmesini engellemek için `EmotionTrackResult` içinde `peak_emotion` ve `peak_emotion_score` alanları takip edilir.

### 2.7. Sessizlik, Çoklu Konuşmacı ve Belirsizlik Yönetimi
- Sessiz pencereler VAD ile elenir.
- Çoklu konuşmacı: Stereo seslerde split-channels modunda her kanal bağımsız analiz edilir. Mono seslerde `diarization_enabled=True` olduğunda `SpeakerDiarizer` ile konuşmacı segmentleri ayrıştırılarak her konuşmacı ayrı iz olarak skorlanır.
- Düşük güven ve belirsizlik durumları `confidence_threshold` ile `unknown` etiketine yönlendirilir.

### 2.8. Koddan Doğrulanamayan Bilgiler
- Modelin 40.000 saatlik pseudo-labeling eğitiminde kullanılan kesin veri kaynakları, gürültü profilleri ve SNR seviyeleri kod tabanında mevcut değildir; yalnızca Alibaba makalesine atıf bulunmaktadır.

---

## 3. Bilimsel Literatür İncelemesi

Konuşma Duygu Analizi (Speech Emotion Recognition - SER), akustik sinyallerden duygulanım durumlarının sınıflandırılması ve regresyonunu kapsayan çok disiplinli bir çalışma alanıdır.

### 3.1. Geleneksel Yöntemler ve Akustik Özellik Kümeleri
Derin öğrenme öncesinde duygu analizi el yapımı akustik özelliklerin istatistiksel fonksiyonellerine dayanmaktaydı:
- **Prosodik ve Spektral Özellikler:** Temel frekans ($F_0$, pitch konturu), jitter (frekans düzensizliği), shimmer (genlik düzensizliği), Mel-Frequency Cepstral Coefficients (MFCC), formasyon frekansları ($F_1 - F_4$) ve harmonik gürültü oranı (HNR).
- **eGeMAPS:** Eyben et al. (2015), *"The Geneva Minimalistic Acoustic Parameter Set (GeMAPS) for Voice Research and Affective Computing"*, IEEE Transactions on Affective Computing, DOI: [10.1109/TAFFC.2015.2457417](https://doi.org/10.1109/TAFFC.2015.2457417). 88 temel akustik parametre ile biyolojik ve psikolojik temelli en kompakt öznitelik standardıdır. Destek Vektör Makineleri (SVM) ve Rastgele Orman (Random Forest) ile güçlü bir temel oluşturur.

### 3.2. Derin Öğrenme Yaklaşımları (CNN, LSTM, Attention)
- **Zamansal Dikkat Mekanizmaları:** Mirsamadi et al. (2017), *"Automatic speech emotion recognition using recurrent neural networks with local attention"*, ICASSP 2017, DOI: [10.1109/ICASSP.2017.7952552](https://doi.org/10.1109/ICASSP.2017.7952552). Çerçeve düzeyindeki LSTM temsillerini zamansal dikkatle ağırlıklandırarak duygu taşımayan nötr hecelerin etkisini azaltmıştır.
- **Uçtan Uca CNN-BLSTM:** Trigeorgis et al. (2016), *"Adieu Features? End-to-End Speech Emotion Recognition using a Deep Convolutional Recurrent Network"*, ICASSP 2016. Ham ses dalga formundan doğrudan sürekli boyut kestirimi gerçekleştirmiştir.

### 3.3. Self-Supervised Speech Representations (SSL)
2020 sonrası literatürde temel dönüşüm denetimsiz ön-eğitilmiş akustik modellerle gerçekleşmiştir:
1. **wav2vec 2.0:** Baevski et al. (2020), *"wav2vec 2.0: A Framework for Self-Supervised Learning of Speech Representations"*, NeurIPS 2020, arXiv: [2006.11477](https://arxiv.org/abs/2006.11477). Maskeli gizli temsiller ve kontrastif öğrenme ile konuşmanın akustik yapısını öğrenir.
2. **HuBERT:** Hsu et al. (2021), *"HuBERT: Self-Supervised Speech Representation Learning by Masked Prediction of Hidden Units"*, IEEE/ACM TASLP, DOI: [10.1109/TASLP.2021.3122291](https://doi.org/10.1109/TASLP.2021.3122291). Akustik k-means hedeflerini öngörerek akustik birim ayrıştırması sağlar.
3. **WavLM:** Chen et al. (2022), *"WavLM: Large-Scale Self-Supervised Pre-Training for Full Stack Speech Processing"*, IEEE JSTSP, DOI: [10.1109/JSTSP.2022.3162231](https://doi.org/10.1109/JSTSP.2022.3162231). **Maskeli konuşma gürültü giderme (masked speech denoising)** ve çakışan konuşmacı simülasyonu ile ön eğitilmiştir. SUPERB kıyaslamasında SER görevinde HuBERT ve wav2vec 2.0'a göre belirgin gürültü direnci ve üstün UAR skoru elde etmiştir.
4. **Emotion2Vec / Emotion2Vec+:** Ma et al. (2023/2024), *"emotion2vec: Self-Supervised Pre-Training for Speech Emotion Representation"*, ACL 2024, arXiv: [2312.15185](https://arxiv.org/abs/2312.15185). ASR hedefli modellerin duyguyu gürültü sayıp yok etme eğilimini kırmak için, paralinguistik temsilleri doğrudan hedefleyen temporal chunk kontrastif kaybı kullanmıştır.

### 3.4. Whisper'ın Duygu Analizinde Kullanımı
- **Avantajlar:** Radford et al. (2022) Whisper modeli zayıf denetimli 680.000 saatlik çok dilli veriyle eğitilmiştir. Goron et al. (2024), *"Improving Domain Generalization in Speech Emotion Recognition with Whisper"*, ICASSP 2024, DOI: [10.1109/ICASSP48485.2024.10446416]. Çalışma, Whisper encoder katmanlarının farklı kayıt ortamlarına ve mikrofon varyasyonlarına karşı SSL modellerinden daha dayanıklı alan genellemesi sunduğunu göstermiştir.
- **Kısıtlar:** ASR amaçlı eğitim, fonetik içeriği öne çıkarırken konuşmacının perde ve tını gibi duygu taşıyan paralinguistik varyasyonlarını bastırma eğilimindedir. Bu nedenle saf akustik duygu tanımada WavLM'in gerisinde kalabilir; ancak metin (ASR transkripti) ile akustik özellikleri birleştiren çok modlu (multimodal) sistemler için benzersiz bir tamamlayıcıdır.

### 3.5. Çapraz Küme Genellemesi (Cross-Corpus Generalization) ve Kültürel Farklılıklar
- **Alan Kayması (Domain Shift):** Schuller et al. (2010), *"Cross-corpus speech emotion recognition: Flexibility and feature relevance"* ve Latif et al. (2021), IEEE TAFFC incelemelerinde; bir veri setinde (örn. IEMOCAP) eğitilen modellerin başka bir veri setinde test edildiğinde **başarımın 15 ila 30 mutlak UAR puanı düştüğü** kanıtlanmıştır.
- **Kültürel Dinamikler:** Scherer'in Bileşen Süreç Modeli (Component Process Model) uyarınca, uyarılma (arousal: bağırma, panik) kültürler arasında benzer akustik tepkiler verirken; değerlik (valence: memnuniyet, hoşnutsuzluk) dilden dile değişen yerel fonetik kurallara ve kültürel ifade biçimlerine (display rules) bağlıdır.

---

## 4. Referans Veri Setlerinin Karşılaştırması

Aşağıdaki tablo, literatürdeki standart veri setleri ile Türkçe SER kaynaklarının doğrulanmış özelliklerini karşılaştırmaktadır:

| Veri Seti | Tür & Kaynak | Dil & Konuşmacı | Büyüklük & Süre | Duygu Sınıfları / Boyutlar | Anotasyon Yöntemi | Lisans & Erişim | Mevcut Modelimizle Uygunluk & Riskler |
|---|---|---|---|---|---|---|---|
| **IEMOCAP** | İkili doğaçlama ve senaryolu diyaloglar | İngilizce, 10 aktör (5K/5E), 5 oturum | ~12 saat, 10.039 klip | 4 sınıf odak (Anger, Happy/Excited, Sad, Neutral) + V-A-D | Oturum başına en az 3 hakem (öz bildirim ve harici gözlemci) | Akademik araştırma sözleşmesi (ticari yasak) | **Standart benchmark.** 4 sınıfa eşleme tam uyar. Risk: Oturum içi konuşmacı sızıntısı (speaker leakage). |
| **MSP-Podcast** | Doğal konuşmalar (podcast yayınlarından derleme) | İngilizce, >1.000 konuşmacı, geniş çeşitlilik | >150 saat, 100.000+ segment | 8 kategori + Sürekli Valence, Arousal, Dominance | Crowdsourcing (dinleyici algısı) + kalite kontrolü | MSP Lab lisansı (akademik, sözleşmeli) | **En gerçekçi doğal konuşma testi.** Modelin çağrı merkezi davranışı için ideal kıyaslama. |
| **CREMA-D** | Laboratuvar ortamında senaryolu cümleler | İngilizce, 91 aktör (48E/43K), çok etnikli | 7.442 klip, ~2.5 saat | 6 duygu (Anger, Disgust, Fear, Happy, Neutral, Sad) | 2.443 MTurk çalışanının algısal oylaması | Açık kaynak (GitHub / Open Access) | **Projede duman testi olarak var.** Dezavantaj: Oyunculuk içerir; 2 aktörlük alt küme genelleme ölçemez. |
| **RAVDESS** | Profesyonel oyuncular, standart nötr cümleler | Kuzey Amerika İngilizcesi, 24 aktör (12E/12K) | 7.356 dosya (ses ve video) | 8 duygu (Calm, Happy, Sad, Angry, Fearful, Surprise, Disgust, Neutral) | Aktör hedefi + 247 jüri doğrulaması | CC BY-NC-SA 4.0 | Çok temiz stüdyo kaydı. Gerçek dünya telefon hatları ve gürültü için yanıltıcı derecede yüksek skor verir. |
| **MELD** | "Friends" dizisi video/ses/metin diyalogları | Amerikan İngilizcesi, dizideki karakterler | 13.708 ifade, 1.433 diyalog | 7 sınıf (Anger, Disgust, Sadness, Joy, Surprise, Fear, Neutral) | 3 bağımsız anotatör; **görsel, işitsel ve metin bağlamı birlikte verilmiştir** | Açık / Akademik kullanım | ⚠️ **Kritik Ayrım:** Yalnızca ses kullanan model bu veri setinde düşük kalır; çünkü sarkazm ve mizah görsel/metin bağlamına dayalı etiketlenmiştir. |
| **EmoDB** | Stüdyo ortamında aktör kayıtları | Almanca, 10 aktör (5E/5K), 10 standart cümle | ~500 ifade, ~25 dakika | 7 sınıf (Anger, Boredom, Disgust, Fear, Happiness, Sadness, Neutral) | 20 dinleyici algı testi (%80+ uzlaşı eşiği) | Açık akademik | Çok küçük, ezber riski çok yüksek, dil Almanca. Modelin çapraz dil uyarılma duyarlılığını test etmek için yararlıdır. |
| **TESS** | Laboratuvarda 200 hedef kelimenin telaffuzu | İngilizce, 2 kadın aktör (26 ve 64 yaş) | 2.800 dosya | 7 sınıf | Tasarım gereği aktör talimatı | Açık akademik | Trivial (tek kelimelik) görev. Akustik ezberleme yaratır; çağrı merkezi için kesinlikle yetersizdir. |
| **SAVEE** | İngiliz aktörler, standart cümleler | İngiliz İngilizcesi, 4 erkek aktör | 480 kayıt | 7 sınıf | 10 denek değerlendirmesi | Açık akademik | Örneklem çok dar (4 kişi), kadın konuşmacı yok. İstatistiki güç sağlamaz. |
| **TURK-SER** (Eriş et al., 2024) | Doğal ve kontrollü Türkçe cümleler | **Türkçe**, 90 farklı konuşmacı | 2.150 ses kaydı | 5 kategori: Öfke, Mutluluk, Üzüntü, Şaşkınlık, Nötr | Hakemli anotasyon protokolü | DergiPark / Akademik yayın | **Türkçe doğrulama için en uygun modern veri seti.** Wav2vec2 ve SSL kıyaslamaları mevcuttur. |
| **TurEV-DB** (Canpolat et al., 2021) | Sözcük düzeyinde kontrollü kayıtlar | **Türkçe**, çeşitli katılımcılar | 1.700+ kelime tokenı, 82 farklı kelime | 4 kategori: Öfkeli, Sakin, Mutlu, Üzgün | Algı testleri (insan algısıyla kıyaslama) | ACL Anthology / Akademik | Kelime düzeyindedir, doğal konuşma akışını içermez ancak akustik fonetik doğrulama sağlar. |
| **KTU-MEDAFE** | Çok modlu kontrollü duygulanım | **Türkçe**, 40 katılımcı | Eşzamanlı ses, EEG ve yüz videosu | Boyutsal ve kategorik etiketler | Biyofizyolojik + anotatör değerlendirmesi | Akademik talep üzerine | Multimodal doğrulama için değerlidir; saf çağrı merkezi senaryosu için laboratuvar ortamıdır. |

---

## 5. Mevcut Modelin Olası Zayıf Noktaları

1. **Aktif Sınıf Uyuşmazlığı (Jeton Açığı):** Sistem sözleşmesinde 9 duygu sınıfı yer almasına karşın, FunASR model kontrol noktaları fiilen yalnızca 4 temel duygu (`angry`, `happy`, `neutral`, `sad`) ve bilinmeyen (`unknown`) jetonlarını üretmektedir. `disgusted` ve `fearful` sınıfları model katmanında 0 olasılık almaktadır; bu sınıflara ait örnekler yanlışlıkla nötr veya öfkeli sınıflarına kaçmaktadır.
2. **Türkçe Prozodi ve Dil Uyumsuzluğu:** Model, Çince ve İngilizce konuşmalarla ön eğitilmiş ve pseudo-labeling ile filtrelenmiştir. Türkçedeki soru vurguları, hece tonlamaları ve son ek vurguları model tarafından sıklıkla yanlışlıkla "şaşkınlık" veya "öfke" uyarılması olarak sınıflandırılma riski taşır.
3. **Telefoni Kodek Bozulması:** Çağrı merkezi sesleri genellikle 8 kHz örnekleme hızında G.711 (A-law/$\mu$-law) veya AMR formatındadır. Model 16 kHz beklediği için yapılan yukarı örnekleme (upsampling) kayıp yüksek frekansları geri getirmez; CREMA-D duman testinde görüldüğü üzere kodek sıkıştırması model başarımında doğrudan %8.33'lük mutlak bir düşüş yaratmaktadır.
4. **Zaman Ortalamasında Uyarılma Kaybı:** Uzun süreli görüşmelerde uygulanan $\bar{p}_e = \frac{\sum w_i p_{i,e}}{\sum w_i}$ formülü, 10 dakikalık görüşmenin 30 saniyesinde öfke patlaması yaşayan bir müşterinin genel skorunu `neutral` yapabilmektedir (Bu açık kod tabanında `peak_emotion` ile kısmen dengelenmiştir, ancak operasyonel eşikleme gerektirir).
5. **Kalibrasyon Yokluğu (Aşırı Güven):** Çıktı olasılıkları ham Softmax değerleridir. Model bilmediği bir aksan veya arka plan gürültüsü duyduğunda da herhangi bir sınıfa %90+ olasılık atayabilmektedir (overconfidence).

---

## 6. Benchmark ve Doğrulama Protokolü

Sistemi bilimsel olarak doğrulamak için tasarlanan 6 aşamalı benchmark stratejisi aşağıdadır:

### Senaryo A: In-Domain Evaluation
- **Amaç:** Modelin kendi eğitim dağılımında teorik tavan başarımını (upper bound) doğrulamak.
- **Tasarım:** Emotion2Vec+ eğitiminde kullanılan açık kaynaklı akademik kısımlardan ayrılmış bağımsız test kümesi.
- **Metrikler:** Accuracy, UAR (Unweighted Average Recall), Macro-F1.
- **Başarı Kriteri:** Literatürde raporlanan ~%74-78 UAR seviyesine erişebilmek.

### Senaryo B: Speaker-Independent Evaluation (Veri Sızıntısını Önleme)
- **Amaç:** Modelin belirli bir kişinin ses tonunu/tınısını ezberlemediğini, genellenebilir duygu örüntülerini öğrendiğini kanıtlamak.
- **Tasarım:** *Leave-One-Speaker-Out (LOSO)* veya *Speaker-Disjoint K-Fold Cross Validation*. Örneğin IEMOCAP üzerinde 5 oturumun her biri sırayla test kümesi yapılırken kalan 4 oturum (ve 8 konuşmacı) eğitim/kalibrasyon için kullanılır.
- **Kritik Kural:** Aynı konuşmacıya ait hiçbir kayıt hem optimizasyon (threshold tuning) hem test aşamasında yer alamaz ($S_{\text{train}} \cap S_{\text{test}} = \emptyset$).

### Senaryo C: Cross-Corpus Evaluation (Alan Kayması Testi)
- **Amaç:** Modelin farklı bir kayıt ortamı, mikrofon ve konuşma türünde nasıl davrandığını görmek.
- **Tasarım:** IEMOCAP veya genel veriyle eğitilen modeli doğrudan **MSP-Podcast** veya **TURK-SER** veri setinde sıfır-atış (zero-shot) olarak test etmek.
- **Etiket Eşleme:** Veri setleri arasındaki sınıf etiketleri ortak bir ontolojiye indirgenmelidir (Standart 4 Sınıf: `angry`, `happy`, `sad`, `neutral`). Eşleşmeyen etiketler (`disgust`, `calm`) ya literatür standardına göre birleştirilmeli (`happy` + `excited`) ya da değerlendirme dışı bırakılmalıdır.

### Senaryo D: Robustness (Dayanıklılık) Evaluation
Aşağıdaki akustik stres faktörleri sentetik ve kontrollü olarak eklenerek performans eğrileri ($UAR(\text{stres})$) çizilmelidir:
1. **Arka Plan Gürültüsü:** MUSAN veya DEMAND veri setlerinden çağrı merkezi arka plan gürültüsü, ofis uğultusu ve gevezelik (babble noise) farklı SNR seviyelerinde ($+20\text{ dB}, +10\text{ dB}, +5\text{ dB}, 0\text{ dB}$) eklenerek test edilir.
2. **Telekominikasyon Kodekleri:** Sesler ITU-T G.711 A-law, $\mu$-law, AMR-NB (8 kHz) ve Opus (16 kbps) kodeklerinden geçirilip tekrar 16 kHz'e açılarak test edilir.
3. **Farklı Pencere Uzunlukları:** 2 sn, 5 sn, 10 sn ve 15 sn pencere uzunluklarının zaman duyarlılığı ve doğruluğa etkisi incelenir.
4. **Düşük Enerji ve Kırpılma (Clipping):** Sinyal kazancı $-12\text{ dB}$ ve $+6\text{ dB}$ değiştirilerek genlik duyarlılığı ölçülür.

### Senaryo E: Calibration ve Confidence Doğrulaması
- **Amaç:** Model "%80 öfkeli" dediğinde, bu tahminlerin gerçekten %80'inin doğru olup olmadığını belirlemek.
- **Tasarım:** Güven skorları 10 eşit aralığa bölünür ($B_m \in [0, 0.1), \dots, [0.9, 1.0]$).
- **Ölçüm:**
  - **Expected Calibration Error (ECE):**
    $$\text{ECE} = \sum_{m=1}^M \frac{|B_m|}{N} |\text{acc}(B_m) - \text{conf}(B_m)|$$
  - **Brier Score:** $\text{BS} = \frac{1}{N} \sum_{i=1}^N \sum_{k=1}^K (p_{ik} - y_{ik})^2$.
- **İyileştirme:** Doğrulama kümesi üzerinde tek parametreli **Temperature Scaling** ($T$) optimize edilir: $\hat{p}_i = \text{Softmax}(\mathbf{z}_i / T)$.

### Senaryo F: İstatistiksel Güvenilirlik
- Sonuçların tesadüfi bir veri bölünmesine bağlı olmadığını kanıtlamak için **Non-parametric Bootstrap** (1.000 yeniden örnekleme) ile %95 güven aralıkları (Confidence Intervals - 95% CI) hesaplanmalıdır.
- İki model (örn. Emotion2Vec Base vs. Large) arasındaki farkın anlamlılığı **McNemar Testi** (sınıflandırma ikili doğruluğu için) ve **Wilcoxon Signed-Rank Testi** (F1 skor dağılımları için) ile test edilmelidir ($p < 0.05$).

---

## 7. Kullanılması Gereken Metriklerin Değerlendirilmesi

Duygu analizi veri setleri doğal olarak **yüksek sınıf dengesizliğine (class imbalance)** sahiptir. Gerçek hayatta veya veri setlerinde `neutral` sınıfı %60-70 oranında bulunurken, `anger` %5-10, `disgust` %1-2 civarındadır.

```
Metrik Karşılaştırma Matrisi:
┌─────────────────┬──────────────────────────────────────────┬─────────────────────────────────────────┐
│ Metrik          │ Ne Zaman Anlamlı?                        │ Risk / Sınırlama                        │
├─────────────────┼──────────────────────────────────────────┼─────────────────────────────────────────┤
│ Accuracy        │ Yalnızca sınıflar tamamen dengeli ise.   │ ÇÖP METRİK: %70 nötr olan veride her   │
│                 │                                          │ şeye nötr diyen model %70 doğruluk alır.│
├─────────────────┼──────────────────────────────────────────┼─────────────────────────────────────────┤
│ UAR             │ Sınıf dengesizliğinde BİRİNCİL REFERANS  │ Sınıf frekanslarını dikkate almaz;      │
│ (Unweighted AR) │ (Interspeech / SER yarışma standardı).   │ azınlık sınıflardaki tekil hatalar skoru│
│                 │ Sınıf duyarlılıklarının aritmetik ort.   │ sert düşürür (istenen bir özelliktir).  │
├─────────────────┼──────────────────────────────────────────┼─────────────────────────────────────────┤
│ Macro-F1        │ Dengesiz sınıflarda her duygunun         │ Örnek sayısı çok az olan sınıflarda     │
│                 │ eşit ağırlıkla temsil edilmesi için.     │ sıfıra bölme / kararsızlık riski.       │
├─────────────────┼──────────────────────────────────────────┼─────────────────────────────────────────┤
│ Confusion Matrix│ Hangi duyguların birbiriyle karıştığını  │ Tek bir skora indirgenemez, tablo       │
│                 │ görmek için (örn. Happy ile Angry).      │ olarak yorumlanması gerekir.            │
├─────────────────┼──────────────────────────────────────────┼─────────────────────────────────────────┤
│ ROC-AUC / PR-AUC│ Olasılık eşiği taranırken (özellikle     │ Çok sınıflı problemlerde One-vs-Rest    │
│                 │ ikili öfke dedektörü gibi görevlerde).   │ olarak hesaplanmalıdır.                 │
├─────────────────┼──────────────────────────────────────────┼─────────────────────────────────────────┤
│ ECE / Brier     │ Sistemin kendine güveninin dürüstlüğünü  │ Sınıflandırma kararı argmax'a göre      │
│                 │ ölçmek ve alarm eşiği belirlemek için.   │ değişmeyebilir, sadece olasılığı düzeltir│
├─────────────────┼──────────────────────────────────────────┼─────────────────────────────────────────┤
│ RTF (Real-Time  │ Üretim ortamında gecikme ve CPU/GPU      │ Donanıma, paralelleştirmeye ve batch    │
│ Factor) & P95 ms│ maliyetini ölçmek için ($T_{inf}/T_{ses}$)│ büyüklüğüne bağımlıdır.                  │
└─────────────────┴──────────────────────────────────────────┴─────────────────────────────────────────┘
```

> **Önemli Bilimsel İlke:** Farklı yayınlarda raporlanan skorlar; veri seti, split yöntemi (speaker-dependent vs. independent), sınıf sayısı (4 sınıf vs. 7 sınıf), değerlendirme protokolü ve ses süresi birebir aynı değilse **kesinlikle doğrudan yarıştırılamaz**.

---

## 8. Emotion Model Alternatiflerinin Karşılaştırması

| Kategori / Model | Bilimsel Dayanak & Kaynak | Beklenen Avantajlar | Bilinen Dezavantajlar | Dil & Veri Seti Uyumu | Model Boyutu & Çıkarım Maliyeti | Lisans Koşulları | Adil Karşılaştırma Şartı |
|---|---|---|---|---|---|---|---|
| **1. Emotion2Vec+ (Mevcut)** | Ma et al. (ACL 2024, arXiv:2312.15185) | Saf duygu için ön eğitilmiş; hafif (Base ~90M); hızlı CPU çıkarımı (RTF ~0.15). | Checkpoint'te sadece 4 duygu aktif; Türkçe sıfır-atış performansı sınırlı. | Çince/İngilizce ağırlıklı pseudo-labeled; Türkçe verisi yok. | 90M - 300M parametre; CPU'da ~1.1 GB RAM. | Açık model ağırlıkları (FunASR Apache 2.0 / Model License). | Aynı 4 sınıfa indirgenmiş test manifesti üzerinde test edilmeli. |
| **2. WavLM Large / Base+** | Chen et al. (IEEE JSTSP 2022) | Maskeli gürültü giderme ön eğitimi sayesinde telefon kodeklerine ve gürültüye en dirençli model. | Saf ASR/SER başlığı içermez; üzerine bir downstream sınıflandırma katmanı eğitilmelidir. | 60.000 saat İngilizce ağırlıklı; zengin akustik temsili sayesinde dillere iyi transfer olur. | ~95M (Base+) / ~315M (Large); CPU RTF ~0.35 - 0.50. | MIT Lisansı (Microsoft). | Aynı dondurulmuş omurga üzerine lineer probe veya hafif MLP eğitilerek kıyaslanmalı. |
| **3. XLS-R (Wav2Vec2 53/128 Dilli)** | Babu et al. (Interspeech 2022) | 128 dilde 436.000 saat ses; **içinde >10.000 saat Türkçe bulunur**. Fonetik ve tonlama temeli Türkçeye en uygun modeldir. | Ham hali duyguya özel değildir; Türkçe duygu etiketli bir veriyle fine-tune edilmek zorundadır. | **Türkçe fonetik temsili mükemmel.** | ~300M - 1B parametre; CPU çıkarımı daha ağırdır (RTF ~0.45). | CC-BY-NC 4.0 veya MIT (Meta AI). | Türkçe TURK-SER veri seti üzerinde 5-fold CV ile fine-tune edilerek yarıştırılmalı. |
| **4. Çok Modlu: Whisper + Metin NLP** | Radford et al. (2022) + Goron et al. (ICASSP 2024) | `sa_stt` (Faster-Whisper) çıktısı ile birleştirilir. Sözcüksel şikayet/öfke ile akustik tonu birleştirir; alaycılık ve sakin öfkeyi yakalar. | İki aşamalı boru hattı; ASR hatası duyguya yansır; saf akustik analizden daha yüksek gecikme. | Türkçe ASR (`sa_stt`) zaten sistemde var; Türkçe BERT sentiment modeli eklenebilir. | Ekstra model yükü az (eğer ASR zaten çalışıyorsa +15 ms). | MIT / Apache 2.0. | Yalnızca transkripti çıkarılabilen net konuşmalar üzerinde değerlendirilmeli. |
| **5. Klasik Akustik Baseline (eGeMAPS + LightGBM)** | Eyben et al. (IEEE TAFFC 2015) | Sıfır derin öğrenme bağımlılığı; ultra hızlı (RTF < 0.01, 2-5 ms); tamamen açıklanabilir fiziksel öznitelikler. | Doğal konuşmada bağlamı ve karmaşık duygu nüanslarını kaçırır; UAR skoru derin modellere göre %10-15 düşüktür. | Dilden bağımsız saf fiziksel parametreler ($F_0$, enerji, formasyon). | < 10 MB RAM; mikrodenetleyicide bile çalışır. | Açık kaynak (openSMILE). | Aynı özellik vektörleri ve test pencereleri üzerinden çalıştırılmalı. |

---

## 9. Duygu Etiketlerinin Doğası ve Bilimsel Sınırları

SER çalışmalarında yapılan en büyük metodolojik hata, modelin çıktısını "insanın o anki kesin iç dünyası veya psikolojik gerçeği" olarak kabul etmektir. Bilimsel literatür bu konuda katı ayrımlar koymaktadır (Scherer, 2005; Russell, 2003):

```
       [Konuşmacının İçsel Durumu (Felt Emotion)]
                          │  (Baskılama, profesyonellik, kültürel kurallar)
                          ▼
       [Akustik Yüzey İfadesi (Expressed Prosody)]
                          │  (Mikrofon, telefon hattı, ortam gürültüsü)
                          ▼
       [Kayıt Edilen Sinyal (Acoustic Signal)]
                          │  (Önyargı, dil aşinalığı, bağlam eksikliği)
                          ▼
       [Anotatör Algısı (Perceived Emotion)]  <--- Veri setlerindeki etiket BURADADIR
                          │
                          ▼
       [Model Tahmini (Statistical Proxy)]    <--- Modelimizin ürettiği sonuç BURADADIR
```

1. **Hissedilen (Felt) vs. Algılanan (Perceived) Duygu:** Çağrı merkezindeki bir müşteri temsilcisi aşırı öfkeli hissetse bile profesyonel eğitim gereği sesini sakin ve nötr tutabilir. Model temsilcinin sesini `neutral` olarak sınıflandırır. Bu bir model hatası değildir; model fiziksel olarak var olan akustik sinyali sınıflandırmaktadır.
2. **Kategorik Sınıflar vs. Boyutsal (Valence-Arousal) Model:**
   - *Kategorik (Ekman):* Anlaşılması kolaydır (`angry`, `happy`), ancak gerçek konuşmada "hafif bıkkınlık", "alaycı sakinlik" veya "endişeli nezaket" gibi durumları tek bir etikete zorlar.
   - *Boyutsal (Russell Circumplex):* Duyguyu iki eksende tanımlar: **Valence** (Negatif $\leftrightarrow$ Pozitif) ve **Arousal** (Düşük Enerji $\leftrightarrow$ Yüksek Enerji).
   - Akustik sinyal **Arousal** boyutunu mükemmel yansıtır (yüksek perde, yüksek şiddet = yüksek uyarılma: öfke veya neşe). Ancak akustik sinyal tek başına **Valence** ayrımında zorlanır (öfkeli bağırma ile sevinçli bağırma benzer akustik uyarılmaya sahiptir).
3. **Öneri:** SesAtlas çağrı merkezi ve operasyonel kullanım senaryosu için;
   - Akustik modül: Öncelikle **Uyarılma (Arousal / Agitation)** ve kaba kategoriler (`angry`, `neutral`, `sad`) üretmelidir.
   - Sentiment modülü: Akustik sonuç metin tabanlı (`sa_stt` transkripti) duygu analiziyle birleştirilmelidir (Late-Fusion).

---

## 10. Önceliklendirilmiş İyileştirme Önerileri

Öneriler; bilimsel geçerlilik, operasyonel güvenilirlik ve uygulama zorluğuna göre seviyelendirilmiştir:

### P0: Bilimsel Geçerlilik ve Kritik Hatalar (Hemen Yapılması Gerekenler)
1. **Model ve Dokümantasyon Sınıf Tutarlılığının Sağlanması:**
   - *Gerekçe:* `EmotionConfig` ve sistem arayüzünde 9 sınıf vadedilirken modelin fiilen 4 sınıf üretmesi bilimsel yanıltmadır.
   - *Eylem:* Arayüzde ve API kontratında modelin aktif sınıfları (`angry`, `happy`, `neutral`, `sad`, `unknown`) net olarak deklare edilmeli, `disgusted` ve `fearful` sınıflarının bu model sürümünde desteklenmediği açıkça belirtilmelidir.
   - *Zorluk:* Çok Düşük (1 gün) | *Bağımlılık:* Yok | *Katkı:* Şeffaflık ve dürüst metrik raporlaması.
2. **Confidence Thresholding (Güven Eşiği) Varsayılanının Aktifleştirilmesi:**
   - *Gerekçe:* Varsayılan `confidence_threshold: 0.0` değeri, modelin 0.25 gibi belirsiz rastgele bir skorda bile öfke alarmı vermesine yol açar.
   - *Eylem:* Çağrı merkezi konfigürasyonlarında eşik en az `0.40` olarak belirlenmeli, altındaki tahminler `unknown` / `uncertain` olarak etiketlenmelidir.
   - *Zorluk:* Düşük (0.5 gün) | *Bağımlılık:* Yok | *Doğrulama:* `test_confidence_threshold_suppresses_low_confidence_predictions`.

### P1: Doğruluk ve Genelleme Kabiliyetini Artıracak Çalışmalar
1. **Türkçe SER Benchmark Veri Seti Entegrasyonu (TURK-SER):**
   - *Gerekçe:* Sistemin Türkçe başarımı şu anda tamamen bilinmemektedir; CREMA-D 36 örnekli İngilizce testi Türkçe çağrıları temsil etmez.
   - *Eylem:* Açık erişimli `TURK-SER` veya `TurEV-DB` veri seti indirilerek projeye `data/benchmarks/turk-ser/` altında bir benchmark manifesti oluşturulmalı ve `sesatlas ser-benchmark` çalıştırılmalıdır.
   - *Zorluk:* Orta (3-5 gün) | *Bağımlılık:* Veri erişim izinleri | *Katkı:* Sistemin Türkçe sıfır-atış (zero-shot) temel doğruluk tabanının ilk kez bilimsel olarak ölçülmesi.
2. **Post-Hoc Kalibrasyon (Temperature Scaling ve ECE Raporlaması):**
   - *Gerekçe:* Aşırı güvenli Softmax skorları çağrı merkezi operatörlerine hatalı eskalasyon alarmları üretir.
   - *Eylem:* `src/sa_app/benchmark/emotion.py` içine ECE ve Brier Score hesaplama fonksiyonları eklenmeli; doğrulama kümesinde sıcaklık ($T$) optimize edilmelidir.
   - *Zorluk:* Orta (2-3 gün) | *Bağımlılık:* Scikit-learn / SciPy | *Katkı:* Güvenilir olasılık tahminleri.

### P2: İleri Araştırma ve Performans İyileştirmeleri
1. **Çok Modlu Hibrit Duygu Analizi (Multimodal Late-Fusion):**
   - *Gerekçe:* Akustik öfke ile alaycı sakin öfke ancak metin ve ses birleştiğinde ayrılabilir.
   - *Eylem:* `sa_stt` Faster-Whisper transkripti, Türkçe BERT sentiment sınıflandırıcısı ile taranmalı; akustik uyarılma skoru ile metin duygu skoru ağırlıklı toplanmalıdır:
     $$S_{\text{final}} = \alpha \cdot S_{\text{acoustic}} + (1 - \alpha) \cdot S_{\text{textual}}$$
   - *Zorluk:* Yüksek (1-2 hafta) | *Bağımlılık:* Türkçe NLP modeli | *Katkı:* Çağrı merkezi öfke yakalama başarımında beklenen %15-20 artış.
2. **XLS-R veya WavLM Tabanlı Türkçe İnce Ayar (Fine-Tuning):**
   - *Gerekçe:* Emotion2Vec Çince/İngilizce temellidir; Türkçe ses verisiyle eğitilmiş çok dilli bir temel model (XLS-R-300M) yerel tonlamaları çok daha iyi yakalar.
   - *Zorluk:* Yüksek (2-3 hafta, GPU eğitimi gerektirir) | *Bağımlılık:* Türkçe etiketli veri kümesi.

---

## 11. Aşamalı Uygulama Planı ve Önerilen İlk Deney

### Aşamalı Yol Haritası
```
Aşama 1: Mevcut Durum Düzeltmesi (Hafta 1)
  ├── Dokümantasyondaki ve API'deki 9-sınıf vaadini modelin gerçek jetonlarına (4 aktif) göre güncelle
  ├── Çağrı merkezi profillerinde confidence_threshold = 0.40 uygula
  └── ECE ve Brier metriklerini benchmark aracına ekle

Aşama 2: Bilimsel Ölçüm ve Türkçe Doğrulama (Hafta 2-3)
  ├── TURK-SER ve CREMA-D (tam set) manifestlerini hazırla
  ├── Speaker-disjoint split ile sıfır-atış (zero-shot) başarımını ölç
  └── Kodek ve gürültü stres testlerini (Robustness matrix) çalıştır

Aşama 3: Model İyileştirme ve Çok Modluluk (Hafta 4+)
  ├── Faster-Whisper transkriptleri ile Multimodal Late-Fusion prototipini kur
  └── Gerekirse XLS-R / WavLM üzerinde hafif bir lineer kafa ile Türkçe adaptasyon sağla
```

---

### Önerilen İlk Bilimsel Deney (Exact First Experiment Protocol)

Bu deney, mevcut kodda hiçbir mimari değişiklik yapmadan sistemin gerçek genelleme yeteneğini ve dil bariyerini ölçmek için tasarlanmıştır.

#### 1. Deneyin Adı
*Emotion2Vec+ Sıfır-Atış Çapraz Dil ve Çapraz Kümeler Arası Dayanıklılık Kıyaslaması.*

#### 2. Gereken Veri
1. **Referans İngilizce Küme:** CREMA-D (tam açık kaynak veri seti: 7.442 dosya) veya IEMOCAP (4 sınıf).
2. **Referans Türkçe Küme:** TURK-SER (2.150 ses dosyası, 90 konuşmacı).
3. **Koşullar:**
   - Ham 16 kHz PCM (Clean).
   - G.711 A-law 8 kHz (Telefoni simülasyonu).

#### 3. Sınıf Eşleme Tablosu (Ortak 4 Sınıf)
Veri setleri ve model aşağıdaki ortak matriste buluşturulur:
- `angry` $\leftarrow$ Anger
- `happy` $\leftarrow$ Happy / Joy
- `neutral` $\leftarrow$ Neutral
- `sad` $\leftarrow$ Sadness
*(Diğer sınıflar değerlendirme dışı bırakılır veya unknown olarak işaretlenir).*

#### 4. Çalıştırılacak Komut ve Ölçülecek Metrikler
```powershell
# 1. Türkçe TURK-SER Manifesti üzerinde benchmark:
python -m sa_app.cli.main --config config/application-callcenter.yaml `
  ser-benchmark --manifest data/benchmarks/turk-ser/manifest.csv --output reports/turk-ser-zero-shot.json

# 2. Tam CREMA-D Manifesti üzerinde benchmark:
python -m sa_app.cli.main --config config/application-callcenter.yaml `
  ser-benchmark --manifest data/benchmarks/crema-d-full/manifest.csv --output reports/crema-d-full.json
```

#### 5. Raporlanacak Çıktılar:
1. **Unweighted Average Recall (UAR)** (Temel kıyas metriği).
2. **Her sınıf için Precision, Recall, F1-Score**.
3. **Confusion Matrix** (Özellikle Türkçe seslerin ne kadarının yanlışlıkla `angry` veya `unknown` çıktığı).
4. **Clean vs. G.711 A-law UAR Delta Kaybı**.
5. **Expected Calibration Error (ECE)**.

---

## 12. Başarı Kriterleri ve Ölçüm Tablosu

Aşağıdaki tablo, sistemin üretim ortamına hazır kabul edilmesi için sağlaması gereken asgari bilimsel eşikleri göstermektedir:

| Değerlendirme Boyutu | Ölçülen Metrik | Mevcut Durum (Ölçülen Smoke Test) | Hedef Üretim Eşiği (Production Gate) | Doğrulama Yöntemi |
|---|---|---|---|---|
| **Dengeli Doğruluk** | UAR (Unweighted Average Recall) | %52.78 (36 örnekli duman testi) | **$\ge$ %65.0** (Doğal Türkçe veride) | TURK-SER / Çağrı Merkezi test seti |
| **Öfke Tespiti Hassasiyeti** | Angry Class Recall | 1.00 (Yapay aktör verisinde) | **$\ge$ %75.0** (Doğal müşteri sesinde) | Çağrı merkezi öfke eskalasyon kayıtları |
| **Yanlış Alarm Oranı** | Neutral $\to$ Angry False Positive Rate | %0.0 (Duman testinde) | **$\le$ %8.0** | Nötr müşteri görüşmeleri seti |
| **Kodek Dayanıklılığı** | Telephony (G.711) vs. Clean UAR Düşüşü | -%8.33 mutlak düşüş | **$\le$ %5.0 mutlak düşüş** | Çok koşullu ses manifesti |
| **Kalibrasyon** | Expected Calibration Error (ECE) | Hesaplanmıyor (Bilinmiyor) | **$\le$ 0.12** | 10-bin güven güvenilirlik diyagramı |
| **Gecikme (Latency)** | Real-Time Factor (RTF - CPU) | 0.13 - 0.24 | **$\le$ 0.30** (Intel Xeon / AMD EPYC) | Benchmark latency raporu |
| **Kısa Pencere Güvenilirliği**| 2.0 saniyelik pencerelerde UAR | Test edilmedi | **$\ge$ %58.0** | Süreye göre dilimlenmiş stres testi |

---

## 13. Riskler, Sınırlamalar ve Açık Araştırma Soruları

1. **Sarkazm ve Pasif Agresiflik Riski:** Sadece akustik inceleme yapan bir model, sakin bir ses tonuyla söylenen *"Harika bir hizmet veriyorsunuz, tebrik ederim!"* şeklindeki ironik bir şikayeti akustik olarak `neutral` veya `happy` olarak değerlendirecektir. Bu durum, metin analizi ile hibritleştirilmediği sürece çözülemez bir fiziksel sınırlamadır.
2. **Kişisel ve Biyolojik Ses Farklılıkları:** Doğal olarak tiz, rezonanslı veya kalın sese sahip bireyler modelin perde ($F_0$) istatistiklerini yanıltarak yanlış duygu sınıflandırmalarına sebep olabilir. Konuşmacı bazlı normalizasyon (Speaker Adaptive Normalization) açık bir araştırma konusudur.
3. **Gürültü Altında Belirsizlik Artışı:** Çağrı merkezi ortamındaki klavye sesleri, nefes sesleri ve hat parazitleri modelin uyarılma katmanlarını tetikleyerek sahte öfke sinyalleri üretebilir. Bu durum VAD'ın konuşma dışı gürültüleri ne kadar iyi temizlediğine doğrudan bağımlıdır.
4. **Veri Gizliliği ve KVKK Kısıtları:** Doğal Türkçe çağrı kayıtlarının toplanması, anonimleştirilmesi ve bağımsız hakemlerce etiketlenmesi yüksek regülasyon ve yasal uyum gerektirir. Modelin kurum içi sentetik verilerle mi yoksa maskelenmiş müşteri kayıtlarıyla mı eğitileceği organizasyonel bir karar noktasıdır.
