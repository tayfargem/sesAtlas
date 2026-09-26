# FAISS indeks uyuşmazlığından kurtarma

## Belirti

Ayarlar kaydedilirken veya uygulanırken aşağıdaki türde bir hata görülebilir:

```text
catalog revision or vector count differs between database
(revision 25, 25 profiles, 276 references) and index files
(revision 1, 4 vectors, 1 centroids)
```

Bu, konuşmacı verisinin bozulduğu anlamına gelmez. SQLite veritabanı (`paths.database`)
konuşmacı profilleri ve referanslarının **kaynak doğrusu**dur. `speakers.faiss` ve yan
dosyaları (`.centroids`, `.binary`, `.centroid-binary`, `.meta.json`) bu katalogdan yeniden
üretilebilen arama hızlandırıcılarıdır.

Örnekte SQLite katalog revision'ı 25 iken disk üzerindeki indeks revision'ı 1'dir; ayrıca
25 profil ve 276 referansa karşı yalnız 4 referans vektörü ile 1 centroid vardır. Bu değerler,
indeks dosyalarının eski veya eksik kaldığını gösterir.

## Güvenli çözüm

1. Ayarlar ekranında **İndeks uyuşmazlığı** alanını `rebuild` yapın.
2. Ayarları kaydedip uygulayın. Uygulama, seçili embedding modeline uygun aktif SQLite
   profillerinden FAISS indeksini yeniden kurar.
3. İşlem sonrasında ayarı isterseniz yeniden `fail` yapabilirsiniz. `fail` varsayılanı,
   beklenmedik katalog/indeks farklılıklarını görünür kıldığı için korunur.

Alternatif olarak, servis kapalıyken `data/indexes/speakers.faiss*` dosyalarını silmek yerine
başka bir klasöre **arşivleyin** ve servisi yeniden başlatın. Eksik indeks, SQLite katalog
boş değilse seçili yeniden kurma politikasıyla yeniden oluşturulur.

## Neden önceki servis çalışmaya devam eder?

Ayarları Uygula/Kaydet işlemi yeni servis ağacını önce tamamen kurar. Yeni arama indeksi
oluşturulamazsa bu geçici ağaç atılır ve çalışan servis atomik olarak değiştirilmez. Bu nedenle
ekrandaki "Önceki servis çalışmaya devam ediyor" mesajı, başarısız ayarın canlı arama servisini
kesmediğini anlatır.

`search.on_mismatch=rebuild` açıkça seçildiğinde veya embedding/profil yaklaşımı değiştiğinde
indeks, veritabanından tekrar üretilir. Yalnız FAISS dosyalarını yeniden oluşturmak kayıp
SQLite profillerini geri getirmez; bu nedenle önce veritabanının erişilebilir olduğundan emin
olun.
