# İnceleme ve Sertleştirme Planı: IVR Kanal Rolü Tespiti

Bu belge, `0.129.0`–`0.130.0` sürümlerinde eklenen IVR tabanlı stereo kanal rolü tespit modülünün teknik inceleme bulgularını ve uygulanan düzeltmeleri kaydeder.

## Kritik düzeltmeler

| # | Sorun | Kök neden | Düzeltme | Durum |
| --- | --- | --- | --- | --- |
| 1 | Tek kanalı sessiz stereo çağrıda `/v1/process` çöküyor | `SpeakerEngine._segments` herhangi bir kanalda konuşma yoksa `NoSpeechDetectedError` fırlatıp tüm dosyayı iptal ediyordu. | `is_multichannel=True` iken sessiz kanal `NO_SPEECH` uyarısıyla boş `SpeakerResult` olarak bırakılır; yalnızca tüm kanallar sessizse hata fırlatılır. | Tamamlandı |
| 2 | `references_dir` her çağrıda diskten yeniden okunup embed ediliyor | `SpeakerEngine._run_channel_role` her çağrıda `load_reference_embeddings_from_dir` çağırıyordu. | `SpeakerEngine` üzerinde `RLock` korumalı önbellek: klasör `(dosya, mtime_ns, boyut)` imzası veya `repository.catalog_revision()` değişmedikçe referanslar yeniden hesaplanmaz. | Tamamlandı |
| 3 | Hat yankısı / sızma durumunda embedding skoru yanıltıcı olabiliyor | `VadRobustness` kısık sızmayı +20 dB yükseltiyor; L2-normalize embedding genlikten bağımsız olduğu için yankı kanalı da yüksek skor alıp `AMBIGUOUS` üretebiliyor. | `channel_role.echo_attenuation_db` (varsayılan `15.0` dB): ham stereo RMS karşılaştırmasında aynı zaman penceresinde diğer kanaldan ≥ 15 dB daha kısık pencereler yankı olarak bastırılır. | Tamamlandı |

## Orta düzey düzeltmeler

| # | Sorun | Kök neden | Düzeltme | Durum |
| --- | --- | --- | --- | --- |
| 4 | `max_windows=6` seyreltmesi kısa IVR anonsunu atlayabiliyor | `np.linspace` 30 saniyeye 6 pencere yayarak etkin adımı ~5–6 saniyeye çıkarıyordu. | Varsayılan `max_windows=12` yapıldı ve `linspace` yerine çağrı başındaki **en erken** `max_windows` pencere seçilerek ilk ~20 sn kesintisiz taranır. | Tamamlandı |
| 5 | `load_reference_embeddings_from_dir` klipleri pencerelemeden ve mono ortalamayla yüklüyor | Uzun/sessiz baş-sonlu referanslar ile 3 sn'lik sorgu pencereleri arasında dağılım farkı oluşuyor; stereo referansta sessiz kanal ortalamayı zayıflatıyordu. | Stereo referansta yüksek enerjili kanal seçilir; referans kliplerde opsiyonel VAD + aynı kayan pencere çıkarımı uygulanır. | Tamamlandı |

## Operasyonel ve dokümantasyon düzeltmeleri

| # | Eksik | Düzeltme | Durum |
| --- | --- | --- | --- |
| 6 | Kalibrasyon eşik taraması (`--sweep`) ve `has_transfer` kırılımı eksikti | `sa_app.benchmark.channel_role.sweep_channel_role_thresholds` eklendi; `scripts/evaluate_channel_role.py` içine `--sweep` ve `by_transfer` raporu eklendi. | Tamamlandı |
| 7 | `docs/architecture/configuration.md` çağrı merkezi örneği `identify` kullanıyordu | Stereo `split_channels` profiline uygun olarak `process` komutuna güncellendi. | Tamamlandı |

## Gerçek veri sonrası takip maddeleri (kapsam dışı bırakılanlar)

- **Bizim kanaldaki IVR bölümünün temsilci eşleştirmesinden hariç tutulması:** Harici kayıtlarla `matched_window_seconds` doğruluğu ölçüldükten sonra ayrı bir yapılandırma bayrağıyla eklenecek.
- **Duygu analizi (`emotion`) ve Web UI (`/ui/analyze`) entegrasyonu:** `/v1/process` çıktısındaki `channelRole` bilgisinin duygu özetine ve arayüz kartlarına taşınması.
