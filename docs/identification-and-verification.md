# Speaker identification ve verification

## Üç farklı problem

| İşlem | Soru | Karşılaştırma |
|---|---|---|
| Enrollment | “Bu kişi için referans profil nasıl oluşturulur?” | Birden fazla referans kendi arasında birleştirilir |
| Identification | “Bu ses katalogdaki kim?” | Sorgu bütün aktif profillerle aranır |
| Verification | “Bu ses iddia edilen kişiye ait mi?” | Sorgu yalnız belirtilen profil ile karşılaştırılır |

## Açık-küme identification

`SpeakerIdentifier` önce backend'den `top_k` aday ister. `open_set=true` iken karar sırası:

1. Aday yoksa `UNKNOWN / NO_CANDIDATES`.
2. Top-1 skor `similarity_threshold` altındaysa `UNKNOWN / BELOW_THRESHOLD`.
3. En az iki aday varsa `top1 - top2`, `min_top1_top2_margin` altında kalırsa
   `UNKNOWN / INSUFFICIENT_MARGIN`.
4. İki koşul da geçilirse `MATCH` ve Top-1 speaker ID döner.

Tek aday olduğunda margin koşulu uygulanmaz. `open_set=false` kapalı-küme modudur ve aday varsa
her zaman Top-1'i seçer; kayıt dışı kişiyi de zorla bir kimliğe atayabileceği için kullanıcı
yüklemelerinde önerilmez.

```mermaid
flowchart TD
    A["Sorgu embedding"] --> B["Top-K cosine araması"]
    B --> C{"Aday var mı?"}
    C -- Hayır --> U1["UNKNOWN: NO_CANDIDATES"]
    C -- Evet --> D{"Top-1 threshold üstünde mi?"}
    D -- Hayır --> U2["UNKNOWN: BELOW_THRESHOLD"]
    D -- Evet --> E{"İki aday ve margin küçük mü?"}
    E -- Evet --> U3["UNKNOWN: INSUFFICIENT_MARGIN"]
    E -- Hayır --> M["MATCH"]
```

## Verification

Verification katalog araması yapmaz. İstenen `speaker_id + model_key` profili SQLite'tan alınır,
sorgu ve profil yeniden normalize edilir, dot product/cosine hesaplanır:

```text
similarity >= verification.similarity_threshold  -> ACCEPT
similarity <  verification.similarity_threshold  -> REJECT
```

Identification ve verification eşikleri ayrı kalmalıdır; iş riskleri farklıdır. Örneğin erişim
kontrolünde yanlış kabul (FAR), kişiselleştirme uygulamasında yanlış ret (FRR) daha önemli olabilir.

## Tek ve çoklu konuşmacı sözleşmesi

- `/v1/identify`, `/v1/verify`, `/v1/embed` ve enrollment tek speaker stream bekler.
- Stereo kanal ayırma veya başka nedenle birden çok stream oluşursa bu uçlar hata verir.
- Bir kayıttaki bütün speaker sonuçları için `/v1/process` kullanılır.
- Diarization geçici `SPEAKER_00` etiketlerini üretir; identification bunları kayıtlı external ID
  ile eşleştirmeye çalışır.

## Hata kaynakları

- Çok kısa konuşma veya VAD'ın fazla kesmesi
- Aynı anda konuşma ve yanlış overlap çözümü
- Enrollment/test arasında farklı mikrofon, oda veya codec
- Duygu, hastalık, fısıltı ve çok farklı konuşma biçimi
- Aynı aile/benzer seslerde küçük Top1–Top2 farkı
- Eğitim dili/domaini ile hedef Türkçe/telefon verisinin uyuşmaması
- Yanlış model profili veya eski indeks revision'ı

Bu etkiler kullanıcı arayüzündeki puanı olasılığa çevrilerek gizlenmemelidir. Ham skor, karar
nedeni ve kullanılan model gözlemlenebilir kalmalıdır.

## Skor kalibrasyonu

`search.score_calibration` devre dışıyken ham skorlar doğrudan eşik ile karşılaştırılır.
Etkinleştirildiğinde skorlar Platt scaling ile olasılık aralığına haritalandırılır. Bu,
açık-küme kararlarının daha yorumlanabilir olmasını sağlar, ancak kalibrasyon parametreleri
(`sigmoid_a`, `sigmoid_b`) domain'e özgü validation verisiyle belirlenmelidir.
