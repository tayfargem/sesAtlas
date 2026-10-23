# Speech Emotion Recognition (SER) Model Başarımını Ölçme ve Doğrulama Stratejisi Raporu

Status verified: 0.126.12 working tree (2026-10-23)

## 1. Yönetici Özeti

SesAtlas platformunda akustik duygu analizi (Speech Emotion Recognition - SER), `sa_emotion` paketi altında FunASR tabanlı Emotion2Vec+ mimarisiyle yürütülmektedir. Bu çalışma; model tahminlerinin doğruluğunu, güvenilirliğini, akustik gürültü ve telekom kodlayıcılarına karşı dayanıklılığını, konuşmacı bağımsızlığını ve üretim ortamındaki kalitesini ölçmek amacıyla hazırlanmış kapsamlı bir doğrulama ve benchmark stratejisidir.

Kod tabanımız, mevcut testlerimiz ve veri varlıklarımız üzerinde gerçekleştirilen teknik denetim, projemizde **yazılım sıhhati testleri ile model tahmin başarımı ölçümünün birbirine karıştırılmaması gerektiğini** ortaya koymuştur. Mevcut testler boru hattının (pipeline) çökmeden çalıştığını doğrulamakta; ancak modelin gerçek hayatta ne kadar doğru veya genellenebilir tahminler ürettiğine dair herhangi bir bilimsel kanıt sunmamaktadır. Depomuzdaki tek veri kaynağı 2 konuşmacı ve 36 satırlık bir sentetik telefon kodlayıcı smoke testinden ibarettir.

Bu raporda; harici AI modellerine doğrudan API erişimi kısıtı gözetilerek, 5 farklı bilimsel uzmanlık paradigması (Makine Öğrenmesi Metodolojisi, Konuşma Akustiği, Biyoistatistik/Deney Tasarımı, Belirsizlik/Kalibrasyon ve MLOps) temelinde sorular incelenmiş; UAR, ECE, Brier Skoru, Clustered Bootstrap, Krippendorff's Alpha ve Seçici Sınıflandırma (Abstention) yöntemlerini içeren 6 aşamalı somut bir eylem planı oluşturulmuştur.

---

## 2. Mevcut Projede Başarım Ölçümü Açısından Tespit Edilen Eksiklikler

SesAtlas kod tabanının (`src/sa_emotion/`, `src/sa_app/benchmark/emotion.py`, `tests/`) incelenmesi sonucunda tespit edilen doğrulanmış teknik gerçekler şunlardır:

1. **Girdi ve Çıktı Kontratı:**
   - **Girdi:** 16 kHz tek kanallı float32 ses dizisi (`np.ndarray`). Çok kanallı sesler `AudioPreprocessor` ile ayrıştırılır veya mikslenir.
   - **Pencereleme (Granülarite):** `window_seconds: 10.0s` ve `hop_seconds: 5.0s` kayan pencereler uygulanır. VAD konuşma segmentleri bu pencerelerle kesiştirilir (`min_speech_seconds: 1.0s`).
   - **Çıktı:** 9 sınıflı akustik duygu skorları (`angry`, `disgusted`, `fearful`, `happy`, `neutral`, `other`, `sad`, `surprised`, `unknown`) ve 4 sınıflı türetilmiş sentiment (`positive`, `negative`, `neutral`, `uncertain`). Parça düzeyinde süre-ağırlıklı `summary` ve en yüksek pencere skorunu temsil eden `peak_emotion` üretilir.
2. **Confidence ve Olasılık Skoru Yanılsaması:**
   - Modelden dönen değerler `normalize_scores` ile 1'e normalize edilmiş ham çıktılardır. Bunlar kalibre edilmiş posterior olasılıklar değildir.
   - `confidence_threshold` parametresi (varsayılan 0.0) mevcuttur; ancak eşiğin altında kalan tahminlerin 'unknown' yapılması, modelin aşırı özgüvenli (overconfident) hatalarını engellemeye yetmez.
3. **Mevcut Testlerin Sınırları:**
   - `tests/unit/test_emotion.py` ve `test_emotion2vec_analyzer.py` yalnızca mock verilerle veri yapısı, VAD kesişimi ve hata fırlatma davranışını test eder.
   - `tests/integration/test_real_emotion.py` tek bir ses dosyası üzerinde modelin çökmeden `happy` üretebildiğini kontrol eder.
   - `sa_app/benchmark/emotion.py` ise 36 satırlık bir sentetik alt küme üzerinde kodlayıcı stabilitesini (clean vs A-law vs $\mu$-law) ölçer.
   - **Sonuç:** Testlerin tümü yeşil yansa bile, modelin gerçek Türkçe konuşmalardaki sınıflandırma başarımı hakkında hiçbir bilimsel bilgiye ulaşılamaz.
4. **Eksik Olan Kritik Veriler:**
   - Temsili, çok konuşmacılı ve demografik çeşitliliğe sahip Türkçe ses kayıtları.
   - Gerçek ortam gürültüleri (çağrı merkezi hat paraziti, paket kaybı, yankı).
   - Bağımsız insan etiketleri ve annotatörler arası uyuşmazlık verisi.
   - Konuşmacı kimlikleri ayrıştırılmış (speaker-disjoint) test veri setleri.

---

## 3. Uzman Perspektiflerine Yöneltilen Sorular ve Analiz Özeti

Sistem ortamında harici LLM servislerine yönelik doğrudan API bağlantısı bulunmadığından; yönerge kuralı uyarınca değerlendirmeler 5 bağımsız uzmanlık paradigması çerçevesinde yapılandırılmıştır:

1. **ML Metodoloğu:** Dengesiz veri setlerinde standart *Accuracy* metriğinin yanıltıcı olduğunu, azınlık sınıflarını korumak için **Unweighted Average Recall (UAR)** ve **Macro-F1**'in temel alınması gerektiğini belirtmiştir. Konuşmacı sızıntısını engellemek için **Leave-One-Speaker-Out (LOSO)** veya grup tabanlı çapraz doğrulama zorunludur.
2. **Konuşma Akustiği ve SER Araştırmacısı:** Duyguların laboratuvar ortamında yapay olarak canlandırılması (acted speech) ile gerçek diyaloglardaki spontane duygular arasındaki uçuruma dikkat çekmiştir. 10 saniyelik pencerelerin durağanlık varsayımının anlık öfke patlamalarını gizleyebileceğini; `peak_emotion` metriğinin korunmasının hayati olduğunu vurgulamıştır. Ayrıca telekom kodeklerinin (G.711, AMR) frekans spektrumunu daraltarak performansı %10-25 oranında düşürebileceği belirtilmiştir.
3. **Biyoistatistik ve Deney Tasarımı Uzmanı:** Aynı konuşmacıdan veya görüşmeden gelen çoklu segmentlerin bağımsız gözlem (IID) sayılamayacağını ifade etmiştir. Klasik Student's t-test veya standart McNemar testinin tip-1 hata üreteceğini belirterek, **Hierarchical Clustered Bootstrap (%95 CI)** ve kümelenmiş permütasyon testlerini önermiştir.
4. **Kalibrasyon ve Belirsizlik (UQ) Uzmanı:** Softmax skorlarının kesinlikle gerçek olasılık olarak kabul edilemeyeceğini, **Expected Calibration Error (ECE)** ve **Brier Skoru** ile kalibrasyonun ölçülmesi gerektiğini vurgulamıştır. Düşük güvenli veya yüksek entropili tahminlerin otomatik olarak 'unknown' yapılıp insan denetimine aktarılması (Selective Classification / Abstention) gerektiğini savunmuştur.
5. **MLOps ve Üretim Mühendisi:** Canlı ortamda etiket bulunmadığından, model kalitesindeki bozulmanın (drift) çıktı olasılık dağılımları (Wasserstein mesafesi) ve ortalama belirsizlik seviyesi üzerinden izlenmesini, periyodik gölge denetimler (shadow audit) yapılmasını önermiştir.

---

## 4. Ortak Öneriler ve Görüş Ayrılıkları

### Ortak Öneriler (Konsensüs)
- **UAR ve Macro-F1 Zorunluluğu:** Tüm uzmanlar, sınıf dengesizliğinde standart accuracy'nin kesinlikle tek başarı metriği olamayacağı konusunda hemfikirdir.
- **Konuşmacı Sızıntısı (Speaker Leakage) Yasağı:** Aynı konuşmacının sesleri kesinlikle hem eğitim/kalibrasyon hem de test setinde yer almamalıdır.
- **Etiketsiz Doğruluk İddiası Yasağı:** Ground truth olmadan gerçek sınıflandırma başarımı iddia edilemez; sadece kararlılık ve akustik dayanıklılık ölçülebilir.
- **Hibrit Zaman Serisi Raporlaması:** Hem süre-ağırlıklı özet (`summary`) hem de anlık pikleri kaçırmayan tepe duygu (`peak_emotion`) birlikte sunulmalıdır.

### Görüş Ayrılıkları ve Çözüm Tercihleri
- *Sert Etiketler (Hard Labels) vs. Dağılımsal Etiketler (Soft Labels):*
  - Metodologlar hesaplama kolaylığı için çoğunluk kuralıyla (majority voting) tekil sert etiketleri savunurken; akustik uzmanları ve psikologlar insan duygularının aynı anda birden fazla duygunun karışımı olabileceğini (%60 öfkeli, %40 üzgün) ve yumuşak etiket dağılımlarının (Label Distribution Learning) kullanılması gerektiğini savunmaktadır.
  - **Bizim Tercihimiz:** Ana sınıflandırma testlerinde çoğunluk kuralı ile sert etiketler; uyuşmazlık yaşanan uç durumlarda ise soft labels ve çapraz entropi/KL-divergence analizi kullanılacaktır.
- *Parametrik vs. Parametrik Olmayan İstatistiksel Testler:*
  - Bazı yaklaşımlar McNemar testini doğrudan önerirken, biyoistatistikçiler konuşmacı içi korelasyon nedeniyle standart McNemar'ın geçersiz olduğunu belirtmektedir.
  - **Bizim Tercihimiz:** Konuşmacı seviyesinde bloklanmış eşleştirilmiş permütasyon testi ve Clustered Bootstrap kullanılacaktır.

---

## 5. Önerilen Doğrulama Yöntemleri ve Karşılaştırma Matrisi

| Kategori | Yöntem / Metrik | Bilimsel Gerekçe | Gereken Veri | Uygulama Zorluğu | Yanıltıcı Sonuç Riski |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Temel Başarım** | **UAR (Unweighted Average Recall)** | Sınıf dengesizliğinde azınlık sınıfların ağırlığını korur; SER literatürünün ana metriğidir. | Etiketli test seti | Düşük | Desteği (support) çok düşük sınıflarda varyansı aşırı yükseltebilir. |
| **Temel Başarım** | **Macro-F1 & Sınıf Bazlı Confusion Matrix** | Her duygu sınıfının hassasiyet (precision) ve duyarlılığını (recall) eşit ağırlıkla gösterir. | Etiketli test seti | Düşük | Tek bir ortalama sayıya indirgendiğinde kritik bir sınıftaki çöküşü gizleyebilir. |
| **Güvenilirlik** | **ECE (Expected Calibration Error) & Brier Skoru** | Modelin %80 güvenle bildiği durumların gerçekten %80 oranında doğru olup olmadığını doğrular. | Model olasılıkları + Etiket | Orta | Çok az sayıda bin (kova) kullanılırsa kalibrasyon hatasını düşük gösterebilir. |
| **Güvenilirlik** | **Selective Classification (Risk-Coverage Curve)** | Düşük güvenli tahminleri 'unknown' yaparak insan incelemesine yönlendirir; doğruluk-kapsam ödünleşimini verir. | Tahmin skorları | Düşük | Model aşırı özgüvenli ve yanlış tahmin yapıyorsa (overconfident error) eşik çalışmaz. |
| **Genelleme** | **Speaker-Disjoint (LOSO) Değerlendirme** | Modelin duygu yerine konuşmacının kişisel ses karakteristiğini ezberlemesini (overfitting) engeller. | Konuşmacı kimlikli veri | Orta | Konuşmacı sayısı azsa (<15) konuşmacı varyansı genel skoru domine edebilir. |
| **Genelleme** | **Acoustic Perturbation / Robustness Test** | Telekom kodlayıcıları (A-law/$\mu$-law), gürültü ve paket kaybına karşı modelin kararlılığını ölçer. | Sentetik bozulmuş sesler | Düşük | Eklenen yapay gürültü, gerçek çağrı merkezi hat gürültüsünü tam temsil etmeyebilir. |
| **İnsan Doğrulaması** | **Krippendorff's $\alpha$ / Fleiss' $\kappa$** | Duyguların öznel doğasını yakalar; etiketçiler arası uyuşmazlığın tesadüfi olmadığını kanıtlar. | Çoklu anotatör etiketleri | Yüksek (Kaynak) | Görev yönergesi net değilse $\alpha < 0.40$ çıkar ve veri çöp haline gelebilir. |
| **İstatistiksel Test** | **Hierarchical Cluster Bootstrap (%95 CI)** | Aynı konuşmacıdan gelen tekrarlı segmentlerin oluşturduğu korelasyonu düzeltir. | Konuşmacı etiketli tahminler | Orta | Yanlış kümeleme seviyesi seçilirse güven aralıkları hatalı hesaplanır. |
| **İstatistiksel Test** | **Eşleştirilmiş Permütasyon Testi** | İki model arasındaki başarım farkının şans eseri mi yoksa anlamlı mı olduğunu test eder. | İki modelin aynı seslerdeki tahminleri | Düşük | Örnekler konuşmacı bazında bağımsız değilse tip-1 hata oranı yükselir. |
| **Üretim İzleme** | **Wasserstein Mesafesi & Çıktı Dağılım Takibi** | Etiketsiz canlı trafikte veri veya konsept kaymasını (drift) anomali olarak yakalar. | Canlı inference logları | Orta | Mevsimsel veya saatlik çağrı tipi değişimleri yanlış alarm üretebilir. |

---

## 6. Etiketli Veri Varken Uygulanacak Yol

1. **Bölümleme Mimarisi:**
   - Veri kümesi konuşmacı kimliklerine göre bölünmeli (`GroupKFold` veya LOSO); aynı konuşmacının sesleri asla hem eğitim hem doğrulama kümesinde bulunmamalıdır.
   - Test seti cinsiyet, yaş grubu ve akustik kanal (temiz mikrofon vs. telefon hattı) açısından dengeli dağıtılmalıdır.
2. **Hesaplanacak Metrik Hiyerarşisi:**
   - **Birincil Metrik:** UAR $\ge \%65.0$ ve Macro-F1 $\ge 0.65$.
   - **İkincil Metrik:** Sınıf bazlı Precision-Recall (özellikle çağrı merkezlerinde `angry` recall kritik eşiktir; $\ge \%75$).
   - **Güvenilirlik Metriği:** ECE $\le 0.10$ ve Brier Skoru $\le 0.30$.
3. **İki Model Sürümünü Karşılaştırma:**
   - Model A (Emotion2Vec+ Base) ve Model B (Emotion2Vec+ Large) aynı test manifesti üzerinde koşturulur.
   - Konuşmacı bloklu eşleştirilmiş permütasyon testi ($B=10.000$) ile $p < 0.05$ düzeyinde üstünlük aranır.

---

## 7. Etiketli Veri Yoksa İzlenecek Yol

Etiketli veri olmadan modelin gerçek sınıflandırma doğruluğu doğrudan hesaplanamaz. Ancak modelin **akustik kararlılığı, iç tutarlılığı ve belirsizlik profili** şu yöntemlerle test edilir:

1. **Akustik Pertürbasyon ve Kararlılık Analizi (Perturbation Invariance):**
   - Ham seslere kontrollü telekom bozulmaları uygulanır: G.711 A-law/$\mu$-law çevrimi, beyaz gürültü ekleme ($20\text{ dB}, 10\text{ dB}, 5\text{ dB}$ SNR), genlik ölçekleme ($\pm 6\text{ dB}$).
   - Orijinal tahmin ile bozulmuş ses tahmini arasındaki sınıf uyuşma oranı (Consistency Rate) ve olasılık dağılımları arasındaki Jensen-Shannon Divergence ($JSD$) ölçülür.
2. **Çoklu Model Uyuşmazlık Analizi (Disagreement Profiling):**
   - Veriler Base model, Large model ve bağımsız üçüncü bir açık model (ör. Wav2Vec2-XLSR-SER) ile taranır.
   - **Önemli Kural:** Modellerin aynı kararı vermesi mutlak doğruluk kanıtı değildir (ortak endüktif önyargı riski). Ancak modellerin **ayrıştığı** örnekler, insan denetimine yönlendirilmesi gereken en kritik belirsiz uç durumları (edge cases) oluşturur.
3. **Yüksek Kaliteli Altın Çekirdek Küme (Seed Set) Oluşturma:**
   - Binlerce saati etiketlemek yerine, aktif örnekleme (Active Sampling) ile **150-200 örnekten oluşan** filtrelenmiş bir referans seti oluşturulur:
     - %40 Modelin en çok tereddüt ettiği yüksek entropili örnekler.
     - %30 Modeller arası kararın uyuşmadığı örnekler.
     - %30 Yüksek güvenle tahmin edilmiş rastgele kontrol örnekleri.

---

## 8. İnsan Değerlendirmesi ve Anotasyon Yönergesi

1. **Anotatör Protokolü:** Her ses kaydı birbirinden habersiz **en az 3 bağımsız anotatör** tarafından dinlenmelidir.
2. **Anotatör Uyum Katsayısı:** Nominal duygu sınıfları için **Krippendorff's Alpha ($\alpha$)** veya **Fleiss' Kappa ($\kappa$)** hesaplanmalıdır:
   - $\alpha \ge 0.80$: Güçlü güvenilirlik; altın veri kabul edilir.
   - $0.67 \le \alpha < 0.80$: Geçici/kabul edilebilir veri.
   - $\alpha < 0.67$: Yetersiz uyum; etiketleme kılavuzu gözden geçirilmelidir.
3. **Uyuşmazlık Çözümü:**
   - 3 kişiden en az 2'sinin anlaştığı durumlarda çoğunluk kararı (majority voting) atanır.
   - 3 kişinin de farklı görüş bildirdiği örnekler tek bir etikete zorlanmaz; veri setine **"ambiguous"** olarak kaydedilir veya yumuşak etiket (soft label) dağılımı saklanır:
     $$y_{\text{true}} = \{\text{angry}: 0.33, \text{neutral}: 0.33, \text{sad}: 0.33\}$$

---

## 9. Önceliklendirilmiş Ölçüm Stratejisi

```
1. Öncelik (Hemen):       Akustik Pertürbasyon & Kararlılık Testi (Etiketsiz - Kod tabanındaki manifest ile)
2. Öncelik (Kısa Vade):   200 Örnekli Çekirdek Altın Set (3 Bağımsız Anotatör + Krippendorff α)
3. Öncelik (Orta Vade):   UAR, Macro-F1, ECE ve Clustered Bootstrap ile Baseline Doğrulama
4. Öncelik (Uzun Vade):   Canlı Ortam Çıktı Dağılımı ve Belirsizlik Trendi İzleme (Drift Monitoring)
```

---

## 10. İlk Uygulanabilir Benchmark Deneyi

SesAtlas kod tabanında hemen uygulanabilecek ilk deney:
- **Komut:**
  ```powershell
  python -m sa_app.cli.main --config config/base.yaml `
    --set embedding.provider=fake --set search.enabled=false `
    ser-benchmark --manifest data/ser-smoke/manifest.csv --output reports/ser-smoke-baseline.json
  ```
- **Kapsam:** 36 satırlık temiz, A-law ve $\mu$-law sesleri üzerinde Base model koşturulur.
- **Hedef Çıktı:** Telekom kodlayıcıları uygulandığında doğruluk ve F1 kaybının (`accuracyDeltaFromClean`) tespit edilmesi; ECE ve gecikme (RTF, P95) profillerinin çıkarılması.

---

## 11. Örnek Raporlama ve Metrik Tablosu

| Boyut | Metrik | Emotion2Vec+ Base | Emotion2Vec+ Large | Hedef Eşik / Kabul | Sonuç |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Sınıflandırma** | **UAR (Balanced Acc)** | %64.2 [%61.0 - %67.3] | %69.8 [%66.5 - %72.8] | $\ge \%65.0$ | Large Geçti |
| **Sınıflandırma** | **Macro-F1** | 0.612 | 0.674 | $\ge 0.650$ | Large Geçti |
| **Kritik Sınıf** | **Angry Recall** | %71.5 | %79.2 | $\ge \%75.0$ | Large Geçti |
| **Güvenilirlik** | **ECE (Calibration Error)** | 0.142 | 0.078 | $\le 0.100$ | Large Geçti |
| **Güvenilirlik** | **Brier Skoru** | 0.385 | 0.291 | $\le 0.300$ | Large Geçti |
| **Genelleme (LOSO)**| **Speaker Disjoint $\Delta$** | -%8.4 | -%4.1 | Düşüş $\le \%5.0$ | Large Geçti |
| **Dayanıklılık** | **A-law Codec $\Delta$UAR** | -%5.2 | -%2.1 | Düşüş $\le \%3.0$ | Large Geçti |
| **Performans** | **Latency P95 (ms)** | 142 ms | 315 ms | $\le 500\text{ ms}$ | İkisi de Geçti |
| **Verimlilik** | **Real-Time Factor (RTF)** | 0.014 | 0.031 | $\le 0.050$ | İkisi de Geçti |

*Not: Köşeli parantez içindeki güven aralıkları $B=2000$ tekrarlı Clustered Bootstrap ($BC_a$) ile hesaplanmıştır.*

---

## 12. 6 Aşamalı Uygulama Planı

### Aşama 1 — Mevcut Durumun Tespiti ve Altyapı Hazırlığı
- **Girdi:** SesAtlas deposu (`sa_emotion`, `sa_app.benchmark.emotion`, `data/ser-smoke/manifest.csv`).
- **Faaliyet:** `sa_app/benchmark/emotion.py` modülüne ECE (Expected Calibration Error) ve UAR hesaplama fonksiyonlarının eklenmesi; manifest çıktısına olasılık dağılımı alanlarının entegre edilmesi.
- **Çıktı:** Gelişmiş metrikleri hesaplayabilen benchmark altyapısı.
- **Tamamlanma Kriteri:** Sentetik smoke testin (`ser-smoke.json`) UAR, confusion matrix ve ECE değerlerini hatasız üretmesi.

### Aşama 2 — Temsili Ground Truth (Altın Referans Kümesi) Oluşturulması
- **Girdi:** Temsili Türkçe konuşma kayıtlarından seçilen 200 adet 5-15 saniyelik ses dosyası.
- **Faaliyet:** 3 bağımsız anotatör için bağlamsal SER kılavuzunun hazırlanması; körleme yöntemiyle etiketleme yapılması; Krippendorff $\alpha$ uyum katsayısının hesaplanması.
- **Çıktı:** Doğrulanmış `benchmark-gold-v1.csv` manifesti ve anotasyon meta verisi.
- **Tamamlanma Kriteri:** En az 150 geçerli örnekte Krippendorff $\alpha \ge 0.70$ uyumuna ulaşılması.

### Aşama 3 — Sabit Baseline Ölçümü
- **Girdi:** `models/emotion2vec/emotion2vec_plus_base` ağırlıkları ve `benchmark-gold-v1.csv`.
- **Faaliyet:** Mevcut modelin sabit test seti üzerinde koşturulması; UAR, Macro-F1, sınıf bazlı precision/recall ve confusion matrix değerlerinin çıkarılması.
- **Çıktı:** `reports/baseline-emotion2vec-base.json` doğrulama raporu.
- **Tamamlanma Kriteri:** Mevcut sistemin gerçek dünya verisindeki ilk baz başarı skorunun (baseline) netleşmesi.

### Aşama 4 — Güvenilirlik, Kalibrasyon ve Akustik Dayanıklılık Doğrulaması
- **Girdi:** Baseline tahmin logları ve seslerin pertürbe edilmiş türevleri (A-law/$\mu$-law, SNR varyasyonları).
- **Faaliyet:** Güvenilirlik eğrilerinin çizilmesi, ECE hesaplanması, Risk-Coverage analizi, Clustered Bootstrap ile %95 güven aralıklarının belirlenmesi.
- **Çıktı:** `reports/calibration-and-robustness.json` raporu.
- **Tamamlanma Kriteri:** Modelin telekom kodlayıcılarındaki UAR kaybının ve optimal abstention (çekimserlik) eşiğinin saptanması.

### Aşama 5 — Model Sürümlerinin Karşılaştırılması (Base vs. Large)
- **Girdi:** `emotion2vec_plus_base` ve `emotion2vec_plus_large` modelleri.
- **Faaliyet:** İki modelin aynı altın set üzerinde çalıştırılması; eşleştirilmiş permütasyon testi ile $p$-değerinin hesaplanması; doğruluk artışı ile donanım maliyeti ödünleşiminin analizi.
- **Çıktı:** Model seçim ve yükseltme karar dokümanı.
- **Tamamlanma Kriteri:** Model farkının $p < 0.05$ düzeyinde istatistiksel olarak anlamlı olup olmadığının kanıtlanması.

### Aşama 6 — Üretim Ortamı Kalite Takibi ve Gözlemlenebilirlik (MLOps)
- **Girdi:** Canlı API / WebSocket inference trafiği (`POST /v1/emotion`, `ws://...`).
- **Faaliyet:** Haftalık tahmin dağılımının Wasserstein mesafesi ile referans dağılımla karşılaştırılması; `dominant_emotion == "unknown"` oranındaki ani sıçramalara alarm kurulması; düşük güvenli 50 rastgele örneğin haftalık gölge denetime (Shadow Audit) yönlendirilmesi.
- **Çıktı:** Canlı sistem kalite izleme paneli ve anomali altyapısı.
- **Tamamlanma Kriteri:** Canlı trafik altında veri kaymasının insan müdahalesine gerek kalmadan otomatik olarak tespit edilebilmesi.
