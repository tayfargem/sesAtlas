# Teknik dokümantasyon

Bu klasör uygulamanın yalnız nasıl çalıştırıldığını değil, her kararın nedenini ve
uygulanabilecek alternatifleri de açıklar. Kod her zaman nihai doğruluk kaynağıdır;
dokümanlardaki **mevcut uygulama** ve **alternatif tasarım** ifadeleri özellikle ayrılmıştır.

## Modül rehberi

| Konu | Doküman | İlgili kod |
|---|---|---|
| Uçtan uca mimari | [architecture.md](architecture.md) | `pipeline.py`, `domain/`, `config/` |
| Ses yükleme, kanal ve VAD | [audio-and-vad.md](audio-and-vad.md) | `audio/`, `vad/` |
| Konuşmacı özellikleri ve embedding modelleri | [speaker-embeddings.md](speaker-embeddings.md) | `embedding/`, `enrollment/centroids.py` |
| Cosine similarity ve vektör arama | [similarity-and-search.md](similarity-and-search.md) | `search/`, `utils/normalization.py` |
| Eski veya eksik FAISS indeksinden kurtarma | [faiss-index-recovery.md](faiss-index-recovery.md) | `search/factory.py` |
| Identification ve verification kararları | [identification-and-verification.md](identification-and-verification.md) | `identification.py` |
| Çoklu konuşmacı ve diarization | [diarization.md](diarization.md) | `diarization/`, `pipeline.py` |
| Akustik duygu analizi ve SER benchmark | [speech-emotion-recognition.md](speech-emotion-recognition.md) | `emotion/`, `benchmark/emotion.py` |
| Enrollment ve SQLite | [enrollment-and-persistence.md](enrollment-and-persistence.md) | `enrollment/`, `persistence/` |
| Benchmark ve veri setleri | [benchmark-and-datasets.md](benchmark-and-datasets.md) | `benchmark/`, `scripts/` |
| REST API, kullanıcı ekranı ve ayarlar | [api-ui-and-configuration.md](api-ui-and-configuration.md) | `api/`, `config/` |
| Arayüz standardı ve yasaklar | [obey_UI.md](obey_UI.md) | `ui/templates/`, `ui/static/` |
| Bilinen sınırlar ve açık teknik borç | [known-limitations.md](known-limitations.md) | Uygulamanın bütünü |
| İndirilmeyen büyük dosyaların envanteri | [artifacts.md](artifacts.md) | `scripts/download_models.py` |

## Yönergeler ve planlar

| Doküman | Durum |
|---|---|
| [obey_UI.md](obey_UI.md) | Yürürlükteki arayüz standardı: yığın, katı kurallar, katman sınırları, bilinen sınırlar |
| [plan_us.md](plan_us.md) | Operator/admin arayüzünün teslim edilen kapsamı ve kapsam dışı maddeler |
| [sesatlas-engine-split.md](sesatlas-engine-split.md) | Motor/uygulama ayrımı (`sa_core`, `sa_speaker`, `sa_stt`, `sa_tts`, `sa_emotion`, `sa_app`) — uygulanacak |
| [revize-ui-adoption.md](revize-ui-adoption.md) | Sonuç görselleştirme ve kuyruk işi (Faz 0/A/B); Faz D sahip kararlarına bağlı |
| [plan_tts.md](plan_tts.md) | TTS entegrasyonu — ayrı proje, henüz uygulanmadı |

## Uçtan uca akış

```mermaid
flowchart LR
    A["Ses dosyası"] --> B["Yükleme ve float32 dönüşümü"]
    B --> C["Süre, resampling ve kanal kararı"]
    C --> D["VAD: konuşma aralıkları"]
    D --> E{"Diarization açık mı?"}
    E -- Hayır --> F["Tek akış / kanal grupları"]
    E -- Evet --> G["Speaker segmentleri ve clustering"]
    F --> H["Segment embeddingleri"]
    G --> H
    H --> I["Normalize centroid"]
    I --> J["NumPy veya FAISS cosine araması"]
    J --> K["Threshold + Top1/Top2 margin"]
    K --> L["MATCH veya UNKNOWN"]
```

## Terminoloji

- **VAD:** Seste insan konuşmasının bulunduğu zaman aralıklarını çıkarır; kimin
  konuştuğunu söylemez.
- **Embedding:** Konuşmacı sesinden öğrenilmiş sabit uzunlukta sayısal temsil. Yaş,
  cinsiyet veya kimlik numarası gibi açık alanlardan oluşmaz.
- **Enrollment:** Bir kişiye ait referanslardan profil centroidi oluşturma.
- **Identification:** Sesin kayıtlı katalogdaki hangi kişiye ait olduğunu arama.
- **Verification:** Sesin iddia edilen tek bir kişiye ait olup olmadığını sınama.
- **Diarization:** “Kim ne zaman konuştu?” sorusunu geçici konuşmacı etiketleriyle yanıtlama.
- **Cosine similarity:** İki embedding yönünün benzerliği; olasılık veya güven yüzdesi değildir.
- **SER:** Konuşmanın akustik özelliklerinden algılanan duygu sınıfını tahmin eder; metin sentiment analizi veya psikolojik teşhis değildir.
