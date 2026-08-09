# Enrollment ve kalıcılık

## Enrollment doğrulaması

`EnrollmentService` her istek için:

1. Referans sayısını `min_reference_count`–`max_reference_count` aralığında doğrular.
2. Her dosyayı ortak audio preprocessor'dan geçirir.
3. Tek stream şartını kontrol eder.
4. VAD ile gerçek konuşma süresini hesaplar.
5. Her referansın `min_speech_seconds_per_reference` koşulunu sağlamasını ister.
6. Konuşma segmentlerini ayrı embed eder.
7. Dosya adı, SHA-256 ve konuşma süresini metadata olarak kaydeder.

Varsayılan en az iki referans ve referans başına en az iki saniye konuşmadır. Üretimde farklı
oturum, cümle ve mümkünse mikrofon koşullarından 3–5 temiz referans daha sağlam profil verir.

## İki seviyeli centroid

Bir referans dosyasındaki segment embeddingleri konuşma süresiyle ağırlıklı ortalanır:

```text
reference_centroid = normalize(sum(duration_i × embedding_i) / sum(duration_i))
```

Farklı referans centroidleri eşit ağırlıklı ortalanıp tekrar normalize edilir:

```text
speaker_profile = normalize(mean(reference_centroids))
```

Bu tasarım, tek uzun dosyanın diğer bağımsız kayıtları ezmesini önler. Alternatif olarak kalite
skoru, SNR veya model uncertainty ile ağırlıklandırma yapılabilir; bunun için güvenilir bir kalite
ölçüsü ve kalibrasyon gerekir.

## SQLite şeması

| Tablo | Amaç |
|---|---|
| `speakers` | Stabil internal ID, external ID, görünen ad ve active durumu |
| `speaker_profiles` | Model anahtarı, boyut, normalized float32 embedding BLOB, checksum ve referans sayısı |
| `enrollment_samples` | Kaynak adı, ses SHA-256 ve konuşma süresi; varsayılan olarak ham ses değil |
| `metadata` | `schema_version` ve `catalog_revision` |

Embedding little-endian `float32` BLOB olarak saklanır ve BLOB SHA-256 ile korunur. SQLite dosyası
Git'e eklenmez; biyometrik profil içerir.

## Yeniden enrollment ve model güvenliği

Aynı external ID ve aynı `model_key` ile enrollment atomik olarak profili ve sample metadata'yı
değiştirir. Farklı model ayrı profil satırıdır. Bir modelin embeddingi başka model uzayına
dönüştürülmez; model değişikliğinde yeniden enrollment gerekir.

Silme soft-delete ile `speakers.active=0` yapar, sonra arama indeksi aktif profillerden yeniden
kurulur. Verinin fiziksel olarak yok edilmesi gereken üretim senaryosu için ayrı hard-delete ve
retention politikası gerekir.

## Arama tutarlılığı

Her profil değişiminde `catalog_revision` artar. FAISS sidecar bu revision'ı taşır. Başlangıçta
model, boyut, metric, normalizasyon, vektör sayısı ve revision birlikte kontrol edilir. Yalnız
FAISS dosyasını rebuild etmek eksik model profilini oluşturmaz.

## Ham ses saklama

`store_reference_audio=false` varsayılandır. Açılırsa speaker ID doğrudan klasör adı yapılmaz;
SHA-256'dan türetilmiş klasöre model bazında kopyalanır. Bu özellik açık olsa bile erişim kontrolü,
şifreleme ve silme süresi PoC tarafından sağlanmaz.

## Alternatif persistence tasarımları

- PostgreSQL + `pgvector`: çok süreçli servis ve merkezi transaction ihtiyacı.
- Obje depolama + metadata DB: ham referansların ayrı lifecycle ile tutulması.
- Şifreli BLOB / OS key store: cihaz kaybı riskine karşı.
- HSM/TEE tabanlı matching: yüksek güvenlikli biyometri senaryoları.
- Event log + yeniden indeksleme: audit ve çok servisli mimari; PoC için gereksiz karmaşık.
