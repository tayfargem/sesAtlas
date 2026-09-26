# Akustik duygu analizi (SER)

## Uygulanan yöntem

SesAtlas, FunASR üzerinden yerel Emotion2Vec+ sınıflandırıcısını kullanır. CPU profili
`emotion2vec_plus_base`, yüksek kapasiteli profil `emotion2vec_plus_large` modelini seçer.
Dış sözleşme dokuz sınıf döndürür: `angry`, `disgusted`, `fearful`, `happy`, `neutral`, `other`,
`sad`, `surprised`, `unknown`. İncelenen Base snapshot'ındaki bazı token'lar `unuse_*`
olduğundan desteklenmeyen ayrıntılı sınıflar sıfır/`unknown` altında normalize edilir. Tam dokuz
sınıf ayrımı gereken değerlendirmede Large profil ayrıca ölçülmelidir.

Bu çıktı söylenen metnin görüşünü veya konuşmacının gerçek ruhsal durumunu kanıtlamaz. API'deki
sentiment alanı yalnız şu akustik eşlemeden türetilir:

- positive: happy
- negative: angry, disgusted, fearful, sad
- neutral: neutral
- uncertain: surprised, other, unknown

## Kurulum ve offline model

```powershell
python scripts/install_project.py
python -m speaker_recognition.cli.main --config config/base.yaml emotion call.wav
```

Bu kurulum SER bağımlılıklarıyla birlikte varsayılan Emotion2Vec+ Base ve CAM++ snapshot'larını
indirir. Yalnız SER modellerini hazırlamak için `--skip-dependencies --models ser` kullanılabilir.

Large modeli ayrıca indirmek veya iki profili hazırlamak için:

```powershell
python scripts/install_project.py --skip-dependencies --models emotion2vec_plus_large
python scripts/install_project.py --skip-dependencies --models ser
```

İndirici sabit Hugging Face revision'larını kullanır ve dosya SHA-256 değerlerini
`models/model-manifest.json` içine yazar. Çıkarım yerel klasörü ve `disable_update=True`
kullanır; çalışma anında model indirmez.

## API ve canlı telefon akışı

`POST /v1/emotion` multipart `audio_file` alanı kabul eder. Sonuç, kanal veya diarization
etiketi başına özet ile 10 saniye pencere / 5 saniye adımlı zaman çizelgesini içerir.
`POST /v1/process`, SER etkin olduğunda aynı sonucu ek `emotion` alanında döndürür.

Mevcut WebSocket istemcileri değişmez. Periyodik sonuç için açıkça opt-in gerekir:

```text
ws://127.0.0.1:8000/v1/stream?emotion=true
```

İlk `emotion` olayı 10. saniyede, sonrakiler 5 saniyelik adımlarla gelir. Olaylar kanal başına
skor taşır. İşleme çıkarımdan yavaş kalırsa bekleyen eski pencere atılır ve
`droppedWindows` alanında bildirilir.

## CREMA-D telefon smoke testi

```powershell
python scripts/download_ser_samples.py
python -m speaker_recognition.cli.main --config config/base.yaml `
  --set app.mode=emotion --set embedding.provider=fake --set search.enabled=false `
  ser-benchmark --manifest data/ser-smoke/manifest.csv --output reports/ser-smoke.json
```

İndirme aracı iki CREMA-D konuşmacısından altı duygu için 12 sabit dosyayı checksum ile
doğrular ve temiz, G.711 A-law, G.711 mu-law koşullarında 36 satırlık manifest üretir. Bu küçük,
oynanmış veri yalnız wiring ve telefon codec duyarlılığı smoke testidir; üretim doğruluğu iddiası
değildir.

Rapor accuracy, balanced accuracy, macro-F1, sınıf metrikleri, confusion matrix, sentiment
doğruluğu, koşul farkları, P50/P95 gecikme ve RTF içerir.

## Daha güçlü benchmark sırası

1. **IEMOCAP:** Yaygın dört sınıflı akademik karşılaştırma; oturum/konuşmacı bağımsız split
   kullanılmalıdır.
2. **MSP-Podcast / SERB:** Büyük ve doğal konuşma benchmark'ı. Akademik lisans gerektirir ve
   telefon bantlı kayıtları özellikle dışlar.
3. **Temsili Türkçe çağrılar:** Üretim kararının zorunlu son adımıdır. Gerçek codec, gürültü,
   kanal sahipliği ve insan etiketleme protokolüyle ölçülmelidir.

MSP-Podcast baseline ve sürekli leaderboard:

- https://github.com/msplabresearch/MSP-Podcast_Challenge
- https://lab-msp.com/MSP-Podcast_Competition/SERB/

SenseVoice aynı toolkit içinde ASR+SER sunar ancak resmî dil kapsamı Türkçeyi içermez. Alan
etiketleri sağlandığında Emotion2Vec veya WavLM tabanlı fine-tuning, sıfır-atış model değişiminden
daha anlamlı bir sonraki adımdır.

## Paket sınırı

`sa_emotion` yalnızca `sa_core` üzerine kurulur ve başka bir motoru içe aktarmaz. Konuşma
etkinliği algılama ve konuşmacı ayrımı **isteğe bağlı enjekte edilen** iş ortaklarıdır: servis
`VoiceActivityDetector` ve `SpeakerDiarizer` arayüzlerine yalnız tip düzeyinde bağlıdır ve ikisi
verilmezse kanal başına saf numpy pencerelemesiyle çalışır. Somut backend'leri (`create_vad`,
`create_diarizer`) seçmek host katmanının işidir:

```python
from sa_app.orchestration import create_emotion_service  # yapılandırmayı okur, backend kurar
from sa_emotion import EmotionAnalysisService            # motor, yalnız sa_core'a bağlı
```

`create_emotion_service` ve `analyze_audio` bu yüzden `sa_emotion` değil `sa_app.orchestration`
içindedir. `tests/unit/test_engine_import_isolation.py`, `sa_emotion`'un torch, funasr,
onnxruntime, sherpa-onnx ve web framework'leri bloklanmış halde içe aktarılabildiğini doğrular.
