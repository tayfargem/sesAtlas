> **Durum: bu plan reddedildi. Uygulanmadı ve uygulanmayacak.**
>
> Bu belge React + Vite + TypeScript + Tailwind + Shadcn + Zustand + Recharts + Lucide
> yığınını öneren bir pitch dokümanıdır. Sahibi (owner) bu yaklaşımı açıkça reddetti:
> sistem 5–10 operatöre kurulur, yani ön yüz ölçekleme sorunu yoktur; derleme hattı,
> paket yöneticisi ve istemci tarafı durum yönetimi yalnızca maliyet getirir.
>
> - **§1 kütüphane tablosu reddedildi.** Kullanılan kütüphaneler sunucu tarafında Jinja2 ile
>   render edilen HTML'de, CDN'den yüklenen mevcut beş kütüphaneyle sınırlıdır. Bkz.
>   [../interface/ui-standard.md](../interface/ui-standard.md) kural 4 ve 6.
> - **§3 Faz 1 (Vite + React + TS + Tailwind + Shadcn) reddedildi.** Yerine sunucu tarafında
>   render edilen tek doğruluk kaynağı korundu; ilerleme çubuğu SSE, grafikler CDN'den
>   gelen küçük kütüphanelerle çizildi.
> - **Bu belgedeki ekran fikirlerinin benimsenen kısmı** için bkz. [ui-adoption.md](ui-adoption.md);
>   Faz A/B/C teslim edildi, Faz D sahibi kararlarını bekliyor.
> - **TTS Laboratuvarı** henüz uygulanmadı; tasarımı [tts.md](tts.md) içinde.
>
> Bu metin yalnızca [ui-adoption.md](ui-adoption.md) planının girdi kaydı olarak saklanır.

Ses işleme, kimliklendirme, STT ve TTS süreçlerini barındıran gelişmiş bir santral analiz paneli için görev bazlı frontend planı ve tasarım (UI/UX) stratejisi şu şekildedir:
------------------------------
## 1. Görev Bazlı Teknoloji ve Kütüphane Seçimi (Hangi İş İçin Ne Kullanılmalı?)

| İş / Fonksiyon | Kullanılacak Kütüphane / Teknoloji | Neden Bu Seçim? |
|---|---|---|
| Ses Dalga Şeması & Oynatıcı | wavesurfer.js (React entegrasyonu ile) | Ses dosyasını görselleştirir. Üzerinde bölge (region) seçmeyi, kesmeyi ve hızı (0.5x, 2x) ayarlamayı sağlar. |
| Konuşmacı Ayrıştırma (Diarization) | wavesurfer.js/dist/plugins/regions | Ses dalgası üzerinde Müşteri ve Temsilci bölümlerini farklı renklerle (örn: Mavi/Yeşil) katman olarak çizmek için en iyi araçtır. |
| Eşleştirme & Kimlik Skorları | Recharts veya ApexCharts | Ses benzerlik oranlarını (%92 eşleşme vb.) ve frekans analizlerini modern, interaktif grafiklerle sunar. |
| Anlık Metin Akışı (Canlı STT) | Lucide React + Yerleşik WebSocket API | Python backend'den gelen canlı kelime akışını milisaniyeler içinde arayüze yansıtır, performanslıdır. |
| Genel Dashboard Arayüzü | Shadcn UI + Tailwind CSS | Tasarıma sıfırdan başlamamak için hazır, erişilebilir ve özelleştirilebilir kurumsal tablo, kart ve modülleri sağlar. |
| Global Durum Yönetimi | Zustand | Oynatılan aktif sesin saniyesi, çalma/duraklatma durumu ve analiz sonuçları gibi verileri tüm sayfalarda senkronize tutar. |

------------------------------
## 2. Tasarım Nasıl Şekillenmeli? (UI/UX Stratejisi)
Ses analiz araçları yoğun veri içerdiğinden, tasarımın karanlık mod (Dark Mode) odaklı, gözü yormayan ve siber analiz panellerini andıran bir yapıda olması tercih edilir.
## Ekran Tasarımları ve Akış Planı:## A. Sol Menü (Navigasyon)

* Çağrı Havuzu (Kuyruk): Netgsm santralinden gelen veya manuel yüklenen, analiz edilmeyi bekleyen ses dosyalarının listesi.
* Ses Veritabanı (Biyometri): Sistemde kayıtlı bilinen kişilerin (örn: dolandırıclık şüphelileri, VIP müşteriler veya tescilli sesler) "ses izi" (voiceprint) profilleri.
* Canlı Analiz: Aktif süren çağrıların anlık STT ve kimliklendirme ekranı.
* TTS Laboratuvarı: Metinden sese dönüştürme ve ses modeli test alanı.

## B. Ana Analiz Ekranı (Merkezi Alan)
Bu ekran 3 dikey veya yatay bölmeye ayrılmalıdır:

   1. Üst Bölme (Ses ve Grafik Alanı):
   * Yan yana veya alt alta iki adet wavesurfer player yer alır (Ses eşleştirme modu için).
      * Ses dalgasının altında, konuşmacıların (Speaker 1 / Speaker 2) kimlikleri zaman çizgisi (timeline) üzerinde renkli şeritler olarak görünür.
   2. Sol/Alt Bölme (Transkripsiyon / STT):
   * Sohbet (Chat) arayüzü şeklinde tasarlanmalıdır. Sol tarafta müşteri, sağ tarafta temsilci baloncukları yer alır.
      * UX İpucu: Buradaki metinde herhangi bir kelimeye tıklandığında, yukarıdaki ses oynatıcı otomatik olarak o kelimenin söylendiği saniyeye (seekTo) atlamalıdır.
   3. Sağ Bölme (Analiz & Kimliklendirme Sonuçları):
   * Kimlik Eşleşme Skoru: Büyük bir dairesel grafik (Radial Bar) ile sesin veritabanındaki bir kişiye benzerlik oranı (Örn: %94.2 Eşleşme - Ahmet Yılmaz).
      * Duygu Analizi (Sentiment Analysis): Çağrının gidişatına göre renk değiştiren (Kırmızı: Öfkeli, Yeşil: Pozitif, Gri: Nötr) duygu durumu göstergeleri.
   
------------------------------
## 3. Önyüz Geliştirme Yol Haritası (Aksiyon Planı)## 🚀 Faz 1: Altyapı ve Statik Tasarım (1.-2. Hafta)

* Vite ile React + TypeScript projesini ayağa kaldırın. Tailwind CSS ve Shadcn UI entegrasyonlarını tamamlayın.
* Dashboard şablonunu (Sidebar, Header, Tablo yapıları) oluşturun.
* Karanlık mod (Dark theme) konfigürasyonunu yapın.

## 🎛️ Faz 2: Ses Oynatıcı ve Görselleştirme Çekirdeği (3.-4. Hafta)

* wavesurfer.js entegrasyonunu yapın. Bir URL'den gelen örnek santral sesini yükleyip oynatma, durdurma, sarma işlevlerini yazın.
* Wavesurfer'ın regions eklentisini kurarak, statik bir JSON verisinden (Örn: [ {start: 0, end: 5, label: "Temsilci"} ]) gelen zaman aralıklarını ses dalgası üzerinde renklendirin.

## 🔄 Faz 3: Backend Entegrasyonu & Gerçek Zamanlı Veri (5.-6. Hafta)

* Python (FastAPI) API'leri ile bağlantıları kurun (Axios vasıtasıyla çağrı listelerini çekme).
* STT için WebSocket Bağlantısı: Canlı ses akışı simülasyonu için WebSocket event'lerini yazın ve gelen metinleri transkripsiyon ekranına anlık olarak "yazılıyor" efektiyle basın.
* Netgsm Webhook'larından Python'a, oradan da ön yüze düşecek "Yeni Çağrı Düştü" bildirim sistemini (Toast Notification) entegre edin.

## 🎚️ Faz 4: TTS ve Biyometri Modülleri (7. Hafta)

* TTS ekranı için bir text-area ve ses modeli seçim kutusu (Dropdown) tasarlayın. Üretilen sesi doğrudan tarayıcıda oynatacak yapıyı kurun.
* İki ses dosyasını karşılaştıran "Ses Eşleştirme" arayüzünü kodlayın.

Planı hayata geçirmek için ilk adımı atabiliriz. İsterseniz:

* React + Vite + Tailwind ile projenin klasör yapısını ve kurulum komutlarını hazırlayabilirim.
* Ya da backend'den (Python) frontend'e gelecek olan STT ve Diarization (konuşmacı ayrıştırma) örnek JSON veri yapısını (API kontratını) tasarlayabiliriz.

Hangi adımdan başlamak istersiniz?

