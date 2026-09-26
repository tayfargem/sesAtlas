# Türkçe konuşmayı metne çevirme (STT)

STT isteğe bağlıdır ve varsayılan olarak kapalıdır. `stt.enabled: true` yapıldıktan sonra API,
ayarlar ekranında seçilen sağlayıcı ve model kimliğini kullanır. Ağır çalışma zamanları tembel
yüklenir; STT kapalıyken çekirdek servis bunlara ihtiyaç duymaz.

| Sağlayıcı | Varsayılan model | Kurulum | Kullanım |
|---|---|---|---|
| `faster_whisper` | `ogulcanakca/faster-whisper-small-tr` | `pip install -e ".[stt]"` | Dengeli varsayılan |
| `wav2vec2` | `mpoyraz/wav2vec2-xls-r-300m-cv7-turkish` | `pip install -e ".[stt-wav2vec]"` | CTC/araştırma |
| `noisy_whisper` | `Cosmobillian/turkish_whisper_for_noisy_datas_v1` | `pip install -e ".[stt-noisy]"` | Gürültülü ses |

`POST /v1/transcribe`, `audio_file` adlı multipart ses dosyasını kabul eder. Arayüzde
“Konuşmayı Metne Çevir” işlemi aynı uç noktayı kullanır. Sonuç; tam metin, zamanlı segmentler,
model kimliği ve işlem süresini içerir.

Her başarılı koşu `stt.output_directory/YYYY-MM-DD/<time>-<run-id>/` altında iki dosya üretir:

- `transcript.txt`: UTF-8 düz metin;
- `result.json`: kaynak dosya adı, UTC zaman, model ve segment metadatası.

Yüklenen ham ses geçici dosyadan işlenir ve yanıt sonrasında silinir. Wav2Vec doğal zaman damgası
üretmediği için tek, bütün-kayıt segmenti döndürür. Streaming bu sürümde desteklenmez.
