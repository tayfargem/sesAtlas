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

## Yerel inference asla API sürecinde çalışmamalı

`net::ERR_EMPTY_RESPONSE` tarzı sessiz çökmeler — uvicorn worker'ının yanıt üretemeden ölmesi —
genellikle doğrudan uç içinde çalışan native model kodundan (sherpa-onnx, onnxruntime,
ctranslate2) gelir: bir segfault veya CUDA abort Python tarafında yakalanamaz ve worker'ı
götürür. Çözüm "daha iyi hata yönetimi" değil kapsüllemedir: ağır inference'ı denetlenen bir alt
sürece taşı (varsayılan `api.inference_executor=subprocess`), sonucu makul bir bütçeyle
zamanlayıp eşle; ölen çocuk yalnızca o isteği kaybettirir. Yanıtı hataları bir `X-Request-ID`
korrelasyon kimliğiyle raporla. Sınırsız "tüm dosyada çalışan" adımları (tam dosya diarization)
yalnız alt süreçle değil, bir tavan parametresiyle (`diarization.max_stream_seconds`) de sınırla.

## Modül seviyesi cache'ler iş parçacığı güvenliğiyle doğmalı

API'de paylaşılan modül seviyesi mutable cache'ler (örn. `matching._simhash_cache` gibi global
bir `dict`) çok iş parçacıklı yol üzerinde yarış durumu üretir. Elle `dict` yerine baştan
`threading.Lock` (veya CPython'da `functools.lru_cache`) kullanmak neredeyse bedavadır; sonradan
sarmalamak kullanım sözleşmesini de değiştirmek zorunda bırakabilir.

## Çizim API'lerinde birim sözleşmesi (WaveSurfer seekTo/setTime)

WaveSurfer 7'de `seekTo()` mutlak saniye değil 0–1 ilerleme kesri alır; mutlak zaman için
`setTime()` vardır. İşitsel `<audio>` elemanının `timeupdate` olayındaki saniye değerini
`seekTo()`'ya vermek, ilerleme katmanının genişliğini ve `clip-path` çokgenini saniye değeri
kadar şişirir (2 sn klipte 1.25 sn → `62.5%` yerine `125%`), yani dalga formunun oynatılan
kısmını görünmez kılar. Ders: üçüncü taraf bir görselleştirme ile kendi DOM'un arasında örtük
bir birim/ölçek sözleşmesi vardır; yakın adlı iki erişimci (`seekTo` / `setTime`) farklı birim
alabilir. Yalnız "hazır" anını değil, oynatma ortasındaki bir örneği de doğrula — hatalı birim
genelde `>%100` genişlik gibi bariz bir taşmayla görünür.

## Yerel `<select>` penceresi X11 kompozitörünü kilitler

"Kaynak sayfasında açılır listeden seçim yapınca Xorg %100'e çıkıyor ve sayfa
yenilenene/kapatılana kadar inmiyor" belirtisi bir uygulama JS/CSS döngüsüne değil, tarayıcının
X11 kompozitörüne işaret eder. Belirleyici ipucu: **uygulama sunucusunu öldürmek döngüyü
durdurmaz** — döngü sayfa içeriğinde değil, tarayıcının kendi prosesindedir. Neden: yerel bir
`<select>` açıldığında Chromium, seçeneği listelemek için ayrı bir X11 override-redirect penceresi
(üstüne binen açılır menü) oluşturur; bazı sürücü/kompozitör kombinasyonlarında bu pencere bir
yeniden-çizim döngüsüne kilitlenir ve X sunucusunu tüketime zorlar. Headless/Xvfb altında
(varsayılan ve `--disable-gpu` yazılım rasterı, yüksek DPI dahil) aynı eylem ölçüldüğünde CPU ~0
kaldı; yani döngü sandbox'ta üretilemez. Kaynak boyutundan bağımsızlık ve "yenilemeye kadar
sürme", hem veri taramasını hem uygulama durumunu eler. Çözüm: imleçli (pointer) aygıtlarda
seçenek listesini sayfa içinde çizmek (`bindCustomSelects`), böylece o X11 penceresi hiç
oluşmaz; dokunmatikte yerel kontrol kalır. Ders: bir OS-penceresi döngüsünü uygulama kodu
"göremese" de uygulama, o pencereyi hiç açmayarak kök nedeni ortadan kaldırabilir; hangi
katmanın (görüntüleyici mi, X mi) yandığını `/proc/<pid>/stat` ile ölçmek hipotezi buraya daralttı.
