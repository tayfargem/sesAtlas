# Lessons learned

## Servis yaşam döngüsü

Bir servis ağacını atomik referans değişimiyle swap etmek tek başına yeterli değildir. Eski ağacın
repository gibi kapatılabilir kaynakları, swap öncesinde başlamış son istek tamamlanana kadar lease
ile yaşatılmalıdır. Ayrıca yapılandırma dosyası hazırlama ve runtime swap aşamaları ayrı sonuçlar
olarak raporlanmalıdır.

## Yerel katalog dayanıklılığı

Bozuk bir registry dosyasını boş katalog gibi yorumlamak veri kaybını gizler. Şemalı doğrulama,
orijinal dosyayı karantinaya alma ve health uyarısı birlikte kullanılmalıdır; süreç kilidi ise çok
worker güvenliği sağlamaz.

## Stereo kanal semantiği

İki fiziksel kanal iki konuşmacı demek değildir. Otomatik ayırma enerji ve kanal korelasyonu gibi
korumalar kullanmalı, kesin kanal ayrımı ise kullanıcının açık seçimi olmalıdır.
