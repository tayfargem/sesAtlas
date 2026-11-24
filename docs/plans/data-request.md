# Veri İsteği: Stereo Çağrı Kayıtları ve IVR Kanal Rolü Kalibrasyonu

Bu belge, harici ortamda tutulan çağrı merkezi kayıtlarından **bizim kanalı (IVR anonsu + temsilci) bulma** modülünün kalibrasyonu ve doğrulaması için gereken veri paketini tanımlar.

## 1. Kapsam ve temel gereksinim

- Kayıtlar stereo olmalıdır: bir kanal bizim taraf (çağrıya göre değişen TTS IVR anonsu + temsilci), diğer kanal müşteri.
- Sol/sağ ataması çağrıdan çağrıya rastgele olduğundan dosya adı, yön veya harici bir kurala göre kanal sıralaması yapılmamış **ham stereo** kayıtlar gereklidir.
- **Kayıtların başı kesilmemiş olmalıdır:** Her kayıt, çağrının bağlandığı andan ve IVR anonsu başlamadan **önce** başlamalıdır. Dışa aktarmada sessizlik kırpma, VAD tabanlı kesme, "yalnızca temsilci-müşteri konuşması" filtresi veya kısaltılmış önizleme uygulanmamış olmalıdır.

## 2. İstenen veri paketi

| Bileşen | Miktar / Biçim | Gerekçe ve kabul ölçütü |
| --- | --- | --- |
| Ham stereo çağrı kayıtları | En az **500 çağrı** (~200 kalibrasyon + ~300 ayrı test kümesi); orijinal stereo WAV/FLAC (mono'ya çevrilmemiş, yeniden kodlanmamış) | Test kümesinde 300 kararlı çağrıda 0 hata, %95 güvenle yanlış oranının ≲ %1 olduğunu gösterir; eşik seçimi ve raporlama birbirinden ayrı tutulur. |
| IVR TTS ses referansları | Aktif kullanılan her IVR TTS sesi/sürümü için **10–20 adet** kısa anons kaydı (her biri 3–10 sn, yalnız IVR sesi içeren temiz veya telefon hattından alınmış kayıt) | Dinamik TTS metni çağrıdan çağrıya değiştiği için modül sabit şablon yerine ses profili (embedding) ile eşleştirme yapar (`ROBOT` profili veya `--references-dir`). |
| Kanal etiketi manifesti | CSV (`path,our_channel,split,has_transfer`); `our_channel` değeri `0` (sol), `1` (sağ) veya `unusable` | Doğru, yanlış, belirsiz oranları ve yazı-tura kıyası (`scripts/evaluate_channel_role.py`) bu etiketlerle hesaplanır. |
| Çift etiketli alt küme | Rastgele seçilmiş ~%10 (~50 çağrı) ikinci bir dinleyici tarafından bağımsız etiketlenir | Etiket güvenilirliğini (annotatörler arası uyum) doğrulamak için. |

## 3. Çeşitlilik ve kenar durumları

Veri kümesi tek bir güne veya tek bir senaryoya sıkışmamalı, aşağıdaki alt grupları içermelidir:

- Farklı günler ve saatler (kalibrasyon ve test ayrımı tarih veya akış bazlı yapılır).
- Gelen (inbound) ve giden (outbound) çağrılar.
- Tüm aktif dinamik TTS IVR akışları ve ses sürümleri (örneğin farklı kadın/erkek TTS sesleri varsa her biri).
- **Yönlendirme / aktarma (`has_transfer=true`) içeren çağrılar:** Aktarma sonrası kanallar yer değiştirebildiğinden, modülün ilk bacak (aktarma öncesi) doğrulaması ile aktarmalı çağrıların etkisi ayrı raporlanır.
- IVR sırasında kapanan çağrılar, bekleme müziği içeren çağrılar, müşteri kanalına IVR yankısı/sızması olan çağrılar ve varsa IVR anonsu içermeyen çağrılar (bu grup doğal olarak `UNDETERMINED` / belirsiz oranını ölçer).

## 4. Zorunlu metaveri ve teslim öncesi kontroller

- **Metaveri sütunları:** anonim çağrı kimliği, tarih, yön (`inbound`/`outbound`), `our_channel` (`0`/`1`/`unusable`), `has_transfer` (`true`/`false`), IVR akış/ses sürümü, örnekleme hızı ve codec bilgisi. Müşteri adı, telefon numarası gibi kişisel veri bulunmamalıdır.
- **Başı kesilmemiş kontrolü:** Teslim öncesinde rastgele 20 dosyada ilk saniyelerin gerçekten IVR anonsunun başlangıcını içerdiği kulakla doğrulanmalıdır.
- **Kanal bütünlüğü kontrolü:** Dosyaların tamamı 2 kanallı stereo olmalı; iki kanalın birbirinin kopyası (çift-mono) olduğu bozuk dışa aktarmalar ayıklanmalı veya işaretlenmelidir.
- **Saklama:** Kayıtlar ve referans sesler Git deposuna eklenmez; harici ortamda veya `.gitignore` kapsamındaki `data/` dizinlerinde (`data/ses_kayitlari/`, `data/ivr-references/`, `data/manifests/*.csv`) tutulur. Örnek manifest biçimi için `data/manifests/channel-role.example.csv` dosyasına bakınız.
