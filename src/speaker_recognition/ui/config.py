# ruff: noqa: E501
"""Self-contained local configuration UI for the PoC API."""

CONFIG_UI_HTML = r"""<!doctype html>
<html lang="tr">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Ses Kimliği · Ayarlar</title>
  <style>
    h1 { margin: 0 0 4px; font-size: clamp(21px, 2.6vw, 32px); }
    .subtitle { color: var(--muted); margin-top: 5px; font-size: 14px; }
    a, button { color: inherit; }
    .shell { width:min(1400px,calc(100% - var(--page-gutter)*2)); margin: auto; padding: var(--space-7) 0 70px; }
    .notice { padding: var(--space-4) var(--space-5); border: 1px solid var(--line-strong); border-radius: var(--radius-card); background: var(--notice-bg); color: var(--notice-text); margin-bottom: var(--space-6); line-height: 1.5; }
    .toolbar { display: flex; flex-wrap: wrap; gap: var(--space-2); align-items: center; margin: var(--space-5) 0 var(--space-6); }
    button, .link-button { min-height: var(--control-md); border: 1px solid var(--line); border-radius: var(--radius-control); padding: 10px 16px; background: var(--panel2); cursor: pointer; font-weight: 700; text-decoration: none; }
    button.primary { background: #087db4; border-color: #32aff0; }
    button.success { background: #147451; border-color: #3dcc95; }
    button:hover, .link-button:hover { filter: brightness(1.16); }
    button:disabled { opacity: .5; cursor: wait; }
    #status { flex: 1; min-width: 280px; color: var(--muted); padding-left: 8px; }
    #status.good { color: var(--good); } #status.bad { color: var(--bad); } #status.warn { color: var(--warn); }
    #searchWrap { flex: 1 1 100%; display: flex; align-items: center; gap: 10px; }
    #searchWrap label { font-weight: 700; font-size: 14px; white-space: nowrap; }
    #search { flex: 1; max-width: 420px; }
    #searchCount { color: var(--muted); font-size: 13px; }
    .empty { color: var(--muted); padding: 24px 4px; font-size: 14px; }
    .summary { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 22px; }
    .chip { background: #0d1728; border: 1px solid var(--line); border-radius: 999px; padding: 7px 11px; color: #c7d7e9; font-size: 13px; }
    .groups { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 560px), 1fr)); gap: var(--space-6); align-items: start; }
    section .field-grid { display: grid; grid-template-columns: 1fr 1fr; }
    section .field-grid .field { grid-template-columns: 1fr; align-content: start; }
    section .field-grid .field input, section .field-grid .field select { width: 100%; }
    section:target { border-color: var(--accent); box-shadow: 0 0 0 3px rgba(73,189,255,.14); }
    .tabs { display:flex; gap:8px; overflow:auto; padding-bottom:4px; margin:0 0 18px; }
    .tabs button { white-space:nowrap; color:var(--muted); }
    .tabs button.active { color:var(--text); border-color:var(--accent); background:#133451; }
    section { background: var(--panel-gradient); border: 1px solid var(--line); border-radius: var(--radius-panel); overflow: hidden; box-shadow: var(--shadow); }
    section h2 { font-size: 17px; margin: 0; padding: var(--space-4) var(--space-5); border-bottom: 1px solid var(--line); background: var(--panel2); }
    section h2 .anchor { float: right; color: var(--muted); text-decoration: none; font-weight: 700; opacity: .55; }
    section h2 .anchor:hover, section h2 .anchor:focus-visible { color: var(--accent); opacity: 1; }
    .field { display: grid; grid-template-columns: minmax(150px, .9fr) minmax(160px, 1.1fr); gap: var(--space-3); padding: var(--space-4) var(--space-5); border-bottom: 1px solid rgba(42,59,85,.55); align-items: center; }
    .field:last-child { border-bottom: 0; }
    label { font-weight: 700; font-size: 14px; }
    .help { display: block; font-weight: 400; font-size: 12px; line-height: 1.35; color: var(--muted); margin-top: 4px; }
    input, select { width: 100%; border: 1px solid var(--line); background: var(--surface-input); color: var(--text); border-radius: var(--radius-control); padding: 10px 12px; outline: none; }
    input:focus, select:focus { border-color: var(--accent); box-shadow: 0 0 0 3px rgba(86,199,255,.12); }
    input[type=checkbox] { width: 22px; height: 22px; accent-color: #28a9e9; justify-self: start; }
    .danger-note { color: var(--warn); }
    pre { white-space: pre-wrap; max-height: 280px; overflow: auto; background: #07101c; border: 1px solid var(--line); border-radius: 12px; padding: 14px; color: #c8ddf0; display: none; }
    @media (max-width: 620px) { .field { grid-template-columns: 1fr; } }
  </style><link rel="stylesheet" href="/ui/theme.css"><script src="/ui/shared.js"></script><script defer src="/ui/theme.js"></script>
</head>
<body>
  <main class="shell">
    <h1>Ayarlar</h1>
    <div class="subtitle">Model ve ses işleme yapılandırmasını yönetin.</div>
    <div class="notice"><strong>Çalışma şekli:</strong> “Kaydet ve uygula” ayarları hemen etkinleştirir ve sonraki açılış için <code>.gui-local.json</code> dosyasına kalıcı yazar (gitignore). Model veya arama motoru değişiminde yeni model yüklenir; mevcut konuşmacı profilleri başka modele otomatik dönüştürülmez.</div>
    <div id="summary" class="summary"></div>
    <div class="toolbar">
      <button id="reload">Yeniden yükle</button>
      <button id="validate" class="primary">Doğrula</button>
      <button id="apply" class="success">Uygula</button>
      <button id="save">Kaydet ve uygula</button>
      <span id="status">Ayarlar yükleniyor…</span>
    </div>
    <div class="toolbar">
      <div id="searchWrap">
        <label for="search">Ayarlarda ara</label>
        <input id="search" type="search" placeholder="Etiket, yol veya açıklama (örn. faiss, eşik, kalibrasyon)" autocomplete="off">
        <button id="searchClear" type="button">Temizle</button>
        <span id="searchCount" role="status" aria-live="polite"></span>
      </div>
    </div>
    <pre id="details"></pre>
    <div id="tabs" class="tabs"></div><div id="groups" class="groups"></div>
  </main>
<script>
const groups = [
  {title:'Uygulama', fields:[
    ['app.mode','Çalışma modu','select','Ana kullanım amacı; servisler yine aynı çekirdek hattı paylaşır.', ['embed','verify','identify','diarize','emotion','full','benchmark']],
    ['app.device','Genel cihaz','select','Auto, CUDA destekli PyTorch ve kullanılabilir GPU varsa CUDA; aksi halde CPU seçer.', ['auto','cpu','cuda']]
  ]},
  {title:'Dosya yolları', fields:[
    ['paths.database','SQLite veritabanı','text','Konuşmacı ve profil centroidlerinin saklandığı dosya.'],
    ['paths.index','FAISS indeks dosyası','text','FAISS seçildiğinde indeksin kaydedileceği yol.'],
    ['paths.models','Model klasörü','text','İnternetsiz çalışma için model cache kökü.'],
    ['paths.enrollment','Enrollment klasörü','text','Referans ses saklama açıksa kullanılacak klasör.'],
    ['paths.calibration','Eşleme kalibrasyonu','text','Skorlama kalibrasyon artefaktının yolu; kalibrasyon zorunluysa güncel olmaması aramayı durdurur.'],
    ['paths.data_sources','Veri kaynakları kaydı','text','Klasör/SQLite kaynak envanterinin tutulduğu SQLite veritabanı.']
  ]},
  {title:'Ses işleme', fields:[
    ['audio.target_sample_rate','Hedef örnekleme','number','Modeller için 16000 Hz önerilir.', null, 1, null, 1],
    ['audio.channel_mode','Kanal modu','select','Auto karar verir; mono downmix yapar; split_channels her kanalı ayrı işler.', ['auto','mono','split_channels']],
    ['audio.prefer_channel_separation','Stereo ayrımını tercih et','boolean','Auto modunda iki kanalı bağımsız konuşmacı akışları olarak işler.'],
    ['audio.max_duration_seconds','Maksimum süre (sn)','number','Daha uzun dosyaya aşağıdaki politika uygulanır. Yalnız konuşmacı kaydında etkindir.', null, 0.1, null, 0.1],
    ['audio.over_duration_policy','Uzun dosya politikası','select','Reject reddeder; truncate yalnız başlangıçtan keser. Yalnız konuşmacı kaydında.', ['reject','truncate']],
    ['audio.analysis_window_origin','Analiz penceresi','select','full tüm kaydı; tail son kısmı, head başlangıcı işler (çağrı merkezi robotunu elemek için). Yalnız konuşmacı kaydında.', ['full','head','tail']],
    ['audio.analysis_window_seconds','Analiz penceresi (sn)','number','Origin full değilse yalnızca bu süre işlenir. Yalnız konuşmacı kaydında.', null, 0, null, 1],
    ['audio.mono_merge','Mono birleştirme','select','mean ortalama; energy_select her pencerede daha parlak kanalı seçer.', ['mean','energy_select']],
    ['audio.merge_window_seconds','Mono birleştirme penceresi (sn)','number','energy_select seçim penceresi uzunluğu.', null, 0.1, null, 0.1],
    ['audio.min_file_duration_seconds','Minimum süre (sn)','number','0 kapalı; daha kısa dosyalar kayıtta atlanır. Yalnız konuşmacı kaydında.', null, 0, null, 1],
    ['audio.min_file_size_bytes','Minimum dosya boyutu (byte)','number','0 kapalı; daha küçük dosyalar kayıtta atlanır. Yalnız konuşmacı kaydında.', null, 0, null, 1024],
    ['audio.skip_policy','Kısa/küçük dosya politikası','select','skip dosyayı atlar; error kuralı hata sayar. Yalnız konuşmacı kaydında.', ['skip','error']]
  ]},
  {title:'VAD — konuşma algılama', fields:[
    ['vad.enabled','VAD etkin','boolean','Sessiz bölümleri embedding işleminden çıkarır.'],
    ['vad.provider','VAD sağlayıcısı','select','Silero gerçek sağlayıcıdır; demo profili deterministik sahte sağlayıcıyı kullanır.', ['silero']],
    ['vad.threshold','Konuşma eşiği','number','Yükseldikçe konuşma kabulü daha katı olur (0–1).', null, 0, 1, 0.01],
    ['vad.min_speech_duration_ms','Minimum konuşma (ms)','number','Daha kısa ses aktiviteleri atılır.', null, 0, null, 10],
    ['vad.min_silence_duration_ms','Minimum sessizlik (ms)','number','Segmentleri ayırmak için gereken sessizlik.', null, 0, null, 10],
    ['vad.robustness.enabled','Otomatik VAD dayanıklılığı','boolean','Düşük seviyeli sesleri güvenli olarak yükseltir ve boş ilk sonuçta sınırlı geri deneme yapar.'],
    ['vad.robustness.target_frame_rms_dbfs','VAD hedef seviyesi (dBFS)','number','Yalnız VAD kopyasının hedef frame RMS seviyesi.', null, -60, 0, 1],
    ['vad.robustness.max_gain_db','Maksimum VAD gain (dB)','number','Otomatik yükseltmenin üst sınırı; embedding sinyalini değiştirmez.', null, 0, 60, 1],
    ['vad.robustness.peak_ceiling_dbfs','VAD peak tavanı (dBFS)','number','Gain sonrası VAD kopyasında clipping önleme tavanı.', null, -30, 0, 0.1],
    ['vad.robustness.silence_threshold_dbfs','Sessizlik eşiği (dBFS)','number','Altındaki kayıtlar retry çalıştırmadan sessiz kabul edilir.', null, -100, 0, 1]
  ]},
  {title:'Diarization', fields:[
    ['diarization.enabled','Diarization etkin','boolean','Tek kayıttaki farklı konuşmacıları zaman segmentlerine ayırır.'],
    ['diarization.provider','Sağlayıcı','select','Sherpa-ONNX gerçek sağlayıcıdır; demo profili deterministik sahte sağlayıcıyı kullanır.', ['sherpa_onnx']],
    ['diarization.expected_speakers','Beklenen konuşmacı','nullable-number','Biliniyorsa sabit küme sayısı; boşsa threshold kullanılır.', null, 1, null, 1],
    ['diarization.min_speakers','Minimum konuşmacı','number','Otomatik kümelemenin alt sınırı.', null, 1, null, 1],
    ['diarization.max_speakers','Maksimum konuşmacı','number','Otomatik kümelemenin üst sınırı.', null, 1, null, 1],
    ['diarization.overlap_detection','Çakışmayı koru','boolean','Aynı anda konuşulan bölgelerin birden çok etikette kalmasına izin verir.'],
    ['diarization.clustering_threshold','Kümeleme eşiği','number','Konuşmacı kümelerini birleştirme hassasiyeti (0–1).', null, 0.01, 0.99, 0.01]
  ]},
  {title:'Embedding modeli', fields:[
    ['embedding.provider','Sağlayıcı','select','Konuşmacı vektörünü üreten model ailesi; demo profili deterministik sahte sağlayıcıyı kullanır.', ['redimnet2','campplus','ecapa']],
    ['embedding.model','Model adı','text','ReDimNet2 için b2; diğer sağlayıcılar kendi sabit checkpointlerini kullanır.'],
    ['embedding.device','Model cihazı','select','Auto kullanılabilir CUDA GPU’yu seçer ve yoksa CPU’ya döner. Elle CUDA seçimi CUDA destekli PyTorch gerektirir.', ['auto','cpu','cuda']],
    ['embedding.l2_normalize','L2 normalize','boolean','Cosine araması için açık tutulmalıdır.'],
    ['embedding.batch_size','Batch boyutu','number','Toplu işlerde bir seferde hedeflenen segment sayısı.', null, 1, null, 1],
    ['embedding.min_segment_seconds','Minimum segment (sn)','number','Daha kısa konuşma segmentlerinden embedding çıkarılmaz.', null, 0.1, null, 0.1],
    ['embedding.segment_aggregation','Segment birleştirme','select','Süre ağırlıklı centroid uzun segmentlere daha fazla ağırlık verir.', ['centroid','duration_weighted_centroid']]
    ,['embedding.window_seconds','Embedding penceresi (sn)','number','Sorgu ve referans için sabit pencere uzunluğu.', null, 0.1, null, 0.1]
    ,['embedding.window_hop_seconds','Embedding pencere adımı (sn)','number','Ardışık pencereler arasındaki adım.', null, 0.1, null, 0.1]
    ,['embedding.max_query_windows','Maksimum sorgu penceresi','number','Tek sorguda rerank için tutulacak pencere sayısı.', null, 1, null, 1]
  ]},
  {title:'Akustik duygu analizi', fields:[
    ['emotion.enabled','Duygu analizi etkin','boolean','Emotion2Vec tabanlı akustik duygu analizini açar.'],
    ['emotion.provider','SER sağlayıcısı','select','Emotion2Vec gerçek sağlayıcıdır; demo profili deterministik sahte sağlayıcıyı kullanır.', ['emotion2vec']],
    ['emotion.model','SER modeli','select','Base CPU için dengeli, Large daha yüksek kapasitelidir.', ['emotion2vec_plus_base','emotion2vec_plus_large']],
    ['emotion.device','SER cihazı','select','Auto kullanılabilir CUDA varsa GPU, aksi halde CPU seçer.', ['auto','cpu','cuda']],
    ['emotion.window_seconds','Duygu penceresi (sn)','number','Her duygu tahmininde kullanılan kayan pencere süresi.', null, 0.1, null, 0.1],
    ['emotion.hop_seconds','Pencere adımı (sn)','number','Canlı akışta iki duygu sonucu arasındaki ilerleme.', null, 0.1, null, 0.1],
    ['emotion.min_speech_seconds','Minimum konuşma (sn)','number','Altındaki pencereler yetersiz konuşma olarak raporlanır.', null, 0.1, null, 0.1]
  ]},
  {title:'Konuşmayı metne çevirme', fields:[
    ['stt.enabled','STT etkin','boolean','Türkçe konuşmayı metne çevirme API ve arayüz seçeneğini açar.'],
    ['stt.provider','STT sağlayıcısı','select','Faster-Whisper dengeli varsayılan; Wav2Vec araştırma; Noisy Whisper gürültülü kayıtlar içindir.', ['faster_whisper','wav2vec2','noisy_whisper']],
    ['stt.model','STT model kimliği','text','Hugging Face veya Faster-Whisper tarafından çözümlenen model kimliği.'],
    ['stt.device','STT cihazı','select','Auto kullanılabilir CUDA varsa GPU, aksi halde CPU seçer.', ['auto','cpu','cuda']],
    ['stt.compute_type','Hesaplama türü','select','Faster-Whisper için INT8 CPU varsayılanıdır; diğer sağlayıcılar bu alanı yok sayar.', ['int8','float16','float32']],
    ['stt.output_directory','Transkript klasörü','text','Her koşu tarih/kimlik altında TXT ve JSON olarak saklanır.']
  ]},
  {title:'Arama', fields:[
    ['search.enabled','Arama etkin','boolean','Kapalıysa kimlik tanımlama çalıştırılmaz.'],
    ['search.backend','Arama motoru','select','NumPy Windows CPU için güvenli; FAISS büyük kataloglar içindir.', ['numpy','faiss']],
    ['search.metric','Metrik','select','Global matching varsayılanı; hibrit cosine ve Hamming skorlarını birleştirir.', ['hybrid','cosine','l2','hamming']],
    ['search.top_k','Aday sayısı','number','Sonuçta tutulacak en yakın konuşmacı sayısı.', null, 1, null, 1],
    ['search.reference_top_k','Reference Top-K','number','Her sorgu penceresi için aday havuzuna alınan kayıt embeddingi.', null, 1, null, 1],
    ['search.centroid_top_k','Centroid Top-K','number','Kişi centroid indeksinden aday havuzuna alınan kişi sayısı.', null, 1, null, 1],
    ['search.max_candidate_speakers','Maksimum aday kişi','number','Ayrıntılı rerank uygulanacak kişi üst sınırı.', null, 1, null, 1],
    ['search.rerank_top_m','Reference Top-M','number','Her sorgu penceresinde ortalaması alınan en iyi referans sayısı.', null, 1, null, 1],
    ['search.reference_evidence_weight','Reference ağırlığı','number','Nihai skorda çoklu reference kanıtının ağırlığı.', null, 0, 1, 0.01],
    ['search.centroid_evidence_weight','Centroid ağırlığı','number','Nihai skorda kişi centroid kanıtının ağırlığı.', null, 0, 1, 0.01],
    ['search.hybrid.cosine_weight','Hibrit cosine ağırlığı','number','Hibrit skordaki normalize cosine payı.', null, 0, 1, 0.01],
    ['search.hybrid.hamming_weight','Hibrit Hamming ağırlığı','number','Hibrit skordaki SimHash Hamming payı.', null, 0, 1, 0.01],
    ['search.require_calibration','Kalibrasyonu zorunlu kıl','boolean','Etkin model için güncel eşleme kalibrasyonu bulunamazsa arama hata verir.'],
    ['search.score_calibration.enabled','Skor kalibrasyonu (Platt)','boolean','Ham eşleşme skorunu olasılık aralığına haritalar. Açtıktan sonra benzerlik eşiği ve margin değerlerini yeniden değerlendirin — eski eşikler ham skorlara göre ayarlıdır.'],
    ['search.score_calibration.sigmoid_a','Kalibrasyon eğimi (a)','number','Platt scaling doğrusunun eğimi; validation verisiyle öğrenilmelidir.', null, -20, 20, 0.1],
    ['search.score_calibration.sigmoid_b','Kalibrasyon kayması (b)','number','Platt scaling doğrusunun kesişmesi; tipik olarak karar sınırına göre seçilir.', null, -10, 10, 0.05],
     ['search.vad_activity_weight','VAD aktivite ağırlığı','number','Referans kalite ağırlığına VAD konuşma oranının katkısı.', null, 0, 1, 0.05],
     ['search.snr_weight','SNR ağırlığı','number','Referans kalite ağırlığına tahmini SNR kalitesinin katkısı.', null, 0, 1, 0.05],
     ['search.snr_saturation_db','SNR doygunluk (dB)','number','SNR kalite katkısının doyduğu seviye.', null, 1, null, 1],
    ['search.on_mismatch','İndeks uyuşmazlığı','select','Fail durur; rebuild SQLite profillerinden indeksi yeniden kurar.', ['fail','rebuild']],
    ['search.faiss.index_type','FAISS indeks tipi','select','flat_ip kesin inner-product aramasıdır; ivf_flat ve hnsw büyük kataloglar için approximate aramadır (disk ve sonuç dağılımı tarama indexiyle farklılaşır).', ['flat_ip','ivf_flat','hnsw']],
    ['search.faiss.nlist','FAISS IVF küme sayısı','number','ivf_flat için küme (nlist) sayısı.', null, 1, 100000, 1],
    ['search.faiss.nprobe','FAISS IVF taranan küme','number','ivf_flat için sorgu başına taranan küme (nprobe) sayısı.', null, 1, 1000, 1],
    ['search.faiss.use_gpu','FAISS GPU','boolean','GPU destekli FAISS kurulumu gerektirir.']
  ]},
  {title:'Kimlik kararı', fields:[
    ['identification.enabled','Tanımlama etkin','boolean','Top-K aday araması ve açık-küme kararı çalıştırılır.'],
    ['identification.open_set','Açık küme','boolean','Kayıtlı olmayan kişilerin UNKNOWN dönmesine izin verir.'],
    ['identification.similarity_threshold','Benzerlik eşiği','number','Top-1 bunun altındaysa UNKNOWN. Skor olasılık değildir.', null, -1, 1, 0.01],
    ['identification.min_top1_top2_margin','Top1–Top2 farkı','number','İlk iki aday fazla yakınsa UNKNOWN döner.', null, 0, 2, 0.01],
    ['verification.similarity_threshold','Cosine doğrulama eşiği','number','Geriye uyumlu cosine ACCEPT/REJECT sınırı.', null, -1, 1, 0.01],
    ['identification.metric_profiles.l2.similarity_threshold','L2 tanıma eşiği','number','L2 final skoru için MATCH sınırı.', null, -1, 1, 0.01],
    ['identification.metric_profiles.l2.min_top1_top2_margin','L2 margin','number','L2 Top1–Top2 minimum farkı.', null, 0, 2, 0.01],
    ['identification.metric_profiles.hamming.similarity_threshold','Hamming tanıma eşiği','number','Hamming final skoru için MATCH sınırı.', null, -1, 1, 0.01],
    ['identification.metric_profiles.hamming.min_top1_top2_margin','Hamming margin','number','Hamming Top1–Top2 minimum farkı.', null, 0, 2, 0.01],
    ['identification.metric_profiles.hybrid.similarity_threshold','Hibrit tanıma eşiği','number','Hibrit final skoru için MATCH sınırı.', null, -1, 1, 0.01],
    ['identification.metric_profiles.hybrid.min_top1_top2_margin','Hibrit margin','number','Hibrit Top1–Top2 minimum farkı.', null, 0, 2, 0.01],
    ['verification.metric_profiles.l2.similarity_threshold','L2 doğrulama eşiği','number','L2 ACCEPT/REJECT sınırı.', null, -1, 1, 0.01],
    ['verification.metric_profiles.hamming.similarity_threshold','Hamming doğrulama eşiği','number','Hamming ACCEPT/REJECT sınırı.', null, -1, 1, 0.01],
    ['verification.metric_profiles.hybrid.similarity_threshold','Hibrit doğrulama eşiği','number','Hibrit ACCEPT/REJECT sınırı.', null, -1, 1, 0.01]
  ]},
  {title:'Enrollment', fields:[
    ['enrollment.aggregation','Referans birleştirme','select','Multi-reference kayıt embeddinglerini korur ve kişi centroidini türetir; sub_center ayrıca aktif referansları gruplayıp her grup için süre-ağırlıklı alt merkezler üretir.', ['multi_reference','centroid','sub_center']],
    ['enrollment.max_sub_centers','Maksimum alt merkez','number','sub_center modunda kişi başına üretilecek en fazla alt merkez sayısı (1–8).', null, 1, 8, 1],
    ['enrollment.sub_center_split_threshold','Alt merkez ayrışma eşiği','number','sub_center modunda iki grubun bölünmesi için gereken minimum cosine mesafesi; referanslar bu eşiğin altında kalırsa tek merkeze dönülür.', null, 0, 1, 0.01],
    ['enrollment.min_total_speech_seconds','Minimum toplam konuşma (sn)','number','Dosya sayısından bağımsız, enrollment için gereken toplam gerçek konuşma.', null, 0.1, null, 0.1],
    ['enrollment.max_total_speech_seconds','Maksimum toplam konuşma (sn)','number','Tek enrollment çağrısında kabul edilen toplam gerçek konuşma üst sınırı.', null, 0.1, null, 0.1],
    ['enrollment.spread_sampling','Yayılmalı örnekleme','boolean','Çok dosyalı konuşmacıda (örn. GSM kanalı) sesi her dosyadan azar azar, sırayla yayarak toplar.'],
    ['enrollment.spread_window_seconds','Yayılma penceresi (sn)','number','Her dosyadan taranan ve örneklenecek ilk bölümün uzunluğu.', null, 1, null, 1],
    ['enrollment.spread_per_file_seconds','Dosya başına ses (sn)','number','Her dosyanın penceresinden alınan maksimum gerçek konuşma süresi.', null, 1, null, 0.5],
    ['enrollment.min_reference_speech_seconds','Minimum reference konuşması','number','Tek kanal kaydında gerekli minimum konuşma.', null, 0.1, null, 0.1],
    ['enrollment.max_clipping_ratio','Maksimum clipping oranı','number','Bu oranın üzerindeki referanslar reddedilir.', null, 0, 1, 0.01],
    ['enrollment.duration_saturation_seconds','Süre doygunluğu (sn)','number','Kalite puanındaki süre katkısı bu değerde doyuma ulaşır; daha uzun kayıt otomatik öne çıkmaz.', null, 0.1, null, 0.1],
    ['enrollment.activity_saturation_ratio','Aktivite doygunluğu','number','Konuşma yoğunluğunun kalite puanına katkısı bu oranda doyar (0–1).', null, 0.01, 1, 0.01],
    ['enrollment.max_active_references','Aktif reference kotası','number','Kişi başına indekslenecek en kaliteli ve çeşitli kayıt sayısı.', null, 1, null, 1],
    ['enrollment.quality_selection_weight','Kalite seçim ağırlığı','number','Aktif reference seçiminde kalite payı.', null, 0, 1, 0.01],
    ['enrollment.diversity_selection_weight','Çeşitlilik seçim ağırlığı','number','Aktif reference seçiminde embedding çeşitliliği payı.', null, 0, 1, 0.01],
    ['enrollment.store_reference_audio','Ham referansı sakla','boolean','Gizlilik nedeniyle varsayılan olarak kapalıdır.'],
    ['enrollment.hard_filtering','Sert kayıt filtreleme','boolean','Açıkken kayıt öncesi sert filtre uygulanır: `enrollment.hard_filter_min_seconds` altındaki kayıtlar atlanır ve kalan her kaydın yalnız son `enrollment.hard_filter_tail_seconds` bölümü analiz edilir. Böylece çağrı başındaki telesekreter/robot anonsları elenir ve gerçek insan sesi hedeflenir. Yalnız konuşmacı kaydında etkindir; analiz/tekil işlemler etkilenmez.'],
    ['enrollment.hard_filter_min_seconds','Min. kayıt süresi (sn)','number','Sert filtrelemede bu sürenin altındaki kayıtlar atlanır (varsayılan 120 = 2 dk).', null, 1, null, 5],
    ['enrollment.hard_filter_tail_seconds','Son bölüm (sn)','number','Sert filtrelemede her kaydın yalnızca son bu süresi analiz edilir (varsayılan 60).', null, 1, null, 5],
    ['enrollment.register_recordings_split','Kayıtları konuşmacılarına böl','boolean','Açıkken tek bir ses kaydı önce diyarlaşır; her konuşmacı `544111_s1`, `544111_s2` ... gibi kayıt türevli kimliklerle kaydedilir. Tek konuşmacı bulunursa düz `544111` kullanılır. Yeniden kayıt aynı kayda ait mevcut kimlikleri ekler; başka kayda ait çakışan kimlik benzersiz bir ek alır. Yalnız kayıt (registration) akışında etkindir; klasik/GSM kaydı etkilenmez.'],
    ['enrollment.registration_split_analysis','Bölme analiz penceresi','select','`full` tüm kaydı analiz eder; `tail` sert filtre penceresini yeniden kullanır (kısa kayıtları atlar, yalnız son bölümü okur) — açılış telesekreter anonslarını elemek için, ana sert filtre anahtarından bağımsızdır.', ['full','tail']],
    ['enrollment.registration_max_personas','Maks. kayıtlı konuşmacı','number','Bir kayıtta en çok konuşan bu kadar kişi kaydedilir; fazlası atlanır (varsayılan 4).', null, 1, null, 1],
    ['enrollment.registration_min_persona_speech_seconds','Min. konuşma süresi (sn)','number','Bölme sonrası bir konuşmacının kaydedilebilmesi için gereken en küçük toplam konuşma süresi.', null, 0.1, null, 0.1],
    ['enrollment.registration_id_suffix','Kimlik sonek','text','Çok konuşmacılı kayıtlarda kimliğe eklenen sonek: `544111` + sonek + `1`.'],
    ['enrollment.gsm_use_channel_sides','GSM kanal ayrımı (sol/sağ)','boolean','Açıkken GSM stereo kayıtlarında sol/sağ kanallar çoğunluk oylamasıyla ayrılır; kapalıyken (önerilen) dosya adındaki gelen/giden etiketi kullanılır.'],
    ['enrollment.gsm_extract_roles','GSM çıkarılacak roller','list','Virgülle ayırın: customer, cc. Varsayılan yalnız müşteri; çağrı merkezi tarafı için cc ekleyin.'],
  ]},
  {title:'Konuşmacı yönetimi', fields:[
    ['speaker_management.dedup_enabled','Kopya tespiti','boolean','Açıkken katalogdaki aktif konuşmacılar birbirleriyle karşılaştırılır; yüksek benzerlik çiftleri Katalog sekmesindeki "Yinelenenleri bul…" aracıyla gruplanır ve mevcut birleştirme akışına beslenir.'],
    ['speaker_management.duplicate_score_threshold','Otomatik birleştirme eşiği','number','Bu benzerliğin (0–1) üzerindeki çiftler aynı kişi kabul edilir ve tek tıkla tüm gruba otomatik olarak birleştirilebilir (varsayılan 0.95).', null, 0, 1, 0.01],
    ['speaker_management.suggestion_score_threshold','Öneri eşiği','number','Bu benzerlik ile otomatik birleştirme eşiği arasındaki çiftler manuel birleştirme önerisi olarak listelenir (varsayılan 0.80). Otomatik eşiği geçemez.', null, 0, 1, 0.01],
    ['speaker_management.dedup_metric','Benzerlik metriği','select','`auto` arama ayarındaki metriği (`search.metric`) kullanır; isterseniz kosinüs, L2, hamming veya hibriti sabitleyin.', ['auto','cosine','l2','hamming','hybrid']],
    ['speaker_management.dedup_top_k','Aday sayısı (top-k)','number','Her konuşmacı için kopya adayı taramasında döndürülen en yakın aday sayısı. Daha büyük değer daha iyi kapsama, daha yavaş tarama demektir.', null, 1, null, 1]
  ]},
  {title:'Benchmark', fields:[
    ['benchmark.enabled','Benchmark etkin','boolean','Çok-model karşılaştırma komutlarını etkinleştirir.'],
    ['benchmark.warmup_runs','Isınma çalıştırması','number','Ölçüm öncesi model ısınma sayısı.', null, 0, null, 1],
    ['benchmark.test_runs','Test çalıştırması','number','Sentetik benchmark tekrar sayısı.', null, 1, null, 1],
    ['benchmark.models','Karşılaştırılacak modeller','list','Virgülle ayırın: redimnet2_b2, campplus, ecapa.'],
    ['benchmark.history_directory','Geçmiş klasörü','text','Dashboard üzerinde gösterilen kalıcı benchmark JSON kayıtlarının klasörü.']
  ]},
  {title:'API, güvenlik ve günlükleme', fields:[
    ['api.max_upload_bytes','Maksimum yükleme (byte)','number','API’nin kabul edeceği en büyük ses dosyası.', null, 1, null, 1],
    ['api.expose_embeddings','Embedding döndür','boolean','Ham vektörlerin API’den alınmasına izin verir; gizlilik riski taşır.'],
    ['api.allow_local_file_dialog','Dosya yöneticisi (Gözat)','boolean','Veri Kaynakları ekranındaki “Dosya yöneticisi” düğmesiyle sistem penceresinden klasör/SQLite seçimini açar. Kapalıyken Gözat 403 döndürür. Uygulamayı güvenilmeyen ağa açacaksanız kapatın.'],
    ['api.allowed_data_roots','İzinli veri kökleri','list','Veri kaynağı olarak eklenebilecek dosya sistemi kökleri; virgülle ayırın (örn. data, D:\\sesarsiv). Dosya yöneticisinden seçilen yollar da bu köklerin içinde olmalıdır. Değişiklik “Uygula” ile anında geçerli olur.'],
    ['api.playback_ttl_seconds','Ses çalar saklama (saniye)','number','Sonuç ekranlarında yeniden dinlenebilmesi için yüklenen sesin geçici olarak saklandığı süre; süre dolunca kayıt silinir.', null, 1, null, 1],
    ['api.cors_origins','CORS origin listesi','list','Tarayıcı tabanlı istemcilere izin verilecek origin’leri virgülle ayırın. Boş bırakılırsa CORS kapalıdır.'],
    ['api.rate_limit_requests','Dakikadaki istek limiti','number','0 kapalıdır; pozitif değer IP başına pencere içindeki istek sayısını sınırlar.', null, 0, null, 1],
    ['api.rate_limit_window_seconds','Rate-limit penceresi (saniye)','number','İstek sayımının tutulacağı kayan pencere uzunluğu.', null, 1, null, 1],
    ['api.auth_required','Bearer kimlik doğrulama','boolean','Açıkken /v1 istekleri ortam değişkenindeki bearer token ile korunur; /health ve /ready herkese açık kalır.'],
    ['api.auth_token_env','Token ortam değişkeni','text','Bearer token’ın okunacağı ortam değişkeninin adı; token’ın kendisi YAML’a yazılmaz.'],
    ['logging.save_intermediate_results','Ara sonuçları kaydet','boolean','Teşhis çıktılarının saklanmasına izin verir.'],
    ['logging.save_embeddings','Embeddingleri kaydet','boolean','Gizlilik nedeniyle varsayılan olarak kapalıdır.']
  ]}
];
let config = null;
let activeCategory='Temel';
const categories={
  'Temel':['Uygulama','Dosya yolları','Ses işleme'],
  'Konuşma':['VAD — konuşma algılama','Diarization'],
  'Modeller':['Embedding modeli','Akustik duygu analizi','Konuşmayı metne çevirme'],
  'Eşleştirme':['Arama','Kimlik kararı'],
  'Kayıt':['Enrollment'],
  'Operasyon':['Konuşmacı yönetimi','Benchmark','API, güvenlik ve günlükleme']
};
const byPath = (obj,path) => path.split('.').reduce((v,k)=>v?.[k],obj);
const slugify = text => String(text).toLowerCase().replace(/[^a-z0-9]+/g,'-').replace(/^-|-$/g,'');
const dangerousPaths = new Set(['api.allow_local_file_dialog','api.expose_embeddings','logging.save_embeddings']);
function putPath(obj,path,value){ const p=path.split('.'); let x=obj; p.slice(0,-1).forEach(k=>x=x[k]); x[p.at(-1)]=value; }
function render(){
  const root=document.getElementById('groups'); root.innerHTML='';
  const tabs=document.getElementById('tabs'); tabs.innerHTML='';
  const term=(document.getElementById('search').value||'').trim().toLowerCase();
  const searching=term.length>0;
  tabs.hidden=searching;
  Object.keys(categories).forEach(name=>{const button=document.createElement('button');button.textContent=name;button.className=name===activeCategory?'active':'';button.onclick=()=>{readForm();activeCategory=name;render()};tabs.appendChild(button)});
  const matches=spec=>{const [path,label,,help]=spec;return !searching||`${path} ${label} ${help||''}`.toLowerCase().includes(term)};
  let total=0;
  groups.filter(group=>searching||categories[activeCategory].includes(group.title)).forEach(group=>{
    const visible=group.fields.filter(spec=>Array.isArray(spec)&&matches(spec));
    if(!visible.length)return;
    total+=visible.length;
    const anchor='cfg-'+slugify(group.title);
    const section=document.createElement('section');
    section.id=anchor;
    section.innerHTML=`<h2 id="${anchor}-title"><a class="anchor" href="#${anchor}" aria-label="${group.title} bölümüne bağlantı">#</a>${group.title}</h2><div class="field-grid"></div>`;
    const grid=section.querySelector('.field-grid');
    visible.forEach(spec=>{
      const [path,label,type,help,options,min,max,step]=spec;
      const row=document.createElement('div'); row.className='field';
      const danger=dangerousPaths.has(path)?' class="danger-note"':'';
      row.innerHTML=`<label for="${path}"${danger}>${label}<span class="help">${help}</span></label>`;
      let input;
      if(type==='select') { input=document.createElement('select'); options.forEach(v=>input.add(new Option(v,v))); }
      else { input=document.createElement('input'); input.type=type==='boolean'?'checkbox':(type==='number'||type==='nullable-number'?'number':'text'); if(min!=null) input.min=min; if(max!=null) input.max=max; if(step!=null) input.step=step; }
      input.id=path; input.dataset.path=path; input.dataset.type=type;
      const value=byPath(config,path);
      if(type==='boolean') input.checked=Boolean(value); else if(type==='list') input.value=(value||[]).join(', '); else input.value=value??'';
      input.addEventListener('change',()=>{
        readForm();
        if(path==='embedding.provider') {
          const modelDefaults={redimnet2:'b2',campplus:'campplus_cn_common',ecapa:'speechbrain_voxceleb'};
          config.embedding.model=modelDefaults[input.value];
          const modelInput=document.getElementById('embedding.model');
          if(modelInput) modelInput.value=config.embedding.model;
        }
        if(path==='stt.provider') {
          const modelDefaults={faster_whisper:'ogulcanakca/faster-whisper-small-tr',wav2vec2:'mpoyraz/wav2vec2-xls-r-300m-cv7-turkish',noisy_whisper:'Cosmobillian/turkish_whisper_for_noisy_datas_v1'};
          config.stt.model=modelDefaults[input.value];
          const modelInput=document.getElementById('stt.model');
          if(modelInput) modelInput.value=config.stt.model;
        }
        updateSummary(); setStatus('Değişiklikler henüz uygulanmadı.','warn');
      });
      row.appendChild(input); grid.appendChild(row);
    }); root.appendChild(section);
  });
  const count=document.getElementById('searchCount');
  if(searching){count.textContent=total?`${total} ayar eşleşti`:'Eşleşen ayar yok';if(!total){const empty=document.createElement('div');empty.className='empty';empty.textContent='Aramanla eşleşen ayar yok. Farklı bir etiket, yol veya açıklama deneyin.';root.appendChild(empty)}}
  else count.textContent='';
  updateSummary();
}
function readForm(){
  document.querySelectorAll('[data-path]').forEach(input=>{
    if(!/^[a-z_][a-z0-9_]*(\.[a-z_][a-z0-9_]*)+$/.test(input.dataset.path||'')) return;
    const type=input.dataset.type; let value;
    if(type==='boolean') value=input.checked;
    else if(type==='number') value=Number(input.value);
    else if(type==='nullable-number') value=input.value===''?null:Number(input.value);
    else if(type==='list') value=input.value.split(',').map(v=>v.trim()).filter(Boolean);
    else value=input.value;
    putPath(config,input.dataset.path,value);
  }); return config;
}
function updateSummary(){
  const values=[`Model: ${byPath(config,'embedding.provider')}`,`Cihaz: ${byPath(config,'embedding.device')}`,`Arama: ${byPath(config,'search.backend')}`,`VAD: ${byPath(config,'vad.enabled')?'açık':'kapalı'}`,`Diarization: ${byPath(config,'diarization.enabled')?'açık':'kapalı'}`,`STT: ${byPath(config,'stt.enabled')?byPath(config,'stt.provider'):'kapalı'}`,`Eşik: ${byPath(config,'identification.similarity_threshold')}`,`Gözat: ${byPath(config,'api.allow_local_file_dialog')?'açık':'kapalı'}`];
  document.getElementById('summary').innerHTML=values.map(v=>`<span class="chip">${v}</span>`).join('');
}
function setStatus(text,kind=''){ const e=document.getElementById('status'); e.textContent=text; e.className=kind; }
function details(value){ const e=document.getElementById('details'); e.textContent=typeof value==='string'?value:JSON.stringify(value,null,2); e.style.display='block'; }
async function request(url,method='GET'){
  const buttons=[...document.querySelectorAll('button')]; buttons.forEach(b=>b.disabled=true);
  try {
    const response=await fetch(url,{method,headers:{'Content-Type':'application/json'},body:method==='GET'?undefined:JSON.stringify(readForm())});
    const data=await response.json(); if(!response.ok) throw data; return data;
  } finally { buttons.forEach(b=>b.disabled=false); }
}
async function load(){ try { const data=await request('/v1/config'); config=data.config; render(); applyHash(); setStatus('Etkin yapılandırma yüklendi.','good'); document.getElementById('details').style.display='none'; } catch(e){ setStatus('Yapılandırma yüklenemedi.','bad'); details(e); } }
// A section anchor may live in another category tab; opening it switches tabs
// so /ui/settings#cfg-arama always reveals the addressed section.
function applyHash(){
  const anchor=location.hash.slice(1);
  if(!anchor.startsWith('cfg-'))return;
  const group=groups.find(g=>'cfg-'+slugify(g.title)===anchor);
  if(!group)return;
  const category=Object.keys(categories).find(name=>categories[name].includes(group.title));
  if(!category)return;
  readForm();activeCategory=category;render();
}
window.addEventListener('hashchange',applyHash);
const searchInput=document.getElementById('search');
let searchTimer=null;
function onSearch(){searchTimer=setTimeout(()=>{readForm();render()},120)}
searchInput.addEventListener('input',onSearch);
searchInput.addEventListener('keydown',e=>{if(e.key==='Escape'){searchInput.value='';readForm();render();searchInput.focus()}});
document.getElementById('searchClear').onclick=()=>{searchInput.value='';readForm();render();searchInput.focus()};
document.getElementById('reload').onclick=load;
document.getElementById('validate').onclick=async()=>{ try { const d=await request('/v1/config/validate','POST'); config=d.config; render(); setStatus('Yapılandırma geçerli.','good'); details(d); } catch(e){ setStatus('Doğrulama başarısız.','bad'); details(e); } };
document.getElementById('apply').onclick=async()=>{ try { const d=await request('/v1/config/apply','POST'); config=d.config; render(); const message=d.requiresEnrollment?'Yeni model aktif. Bu model için kayıtlı profil bulunmadığından konuşmacıları yeniden kaydedin.':`Yeni ayarlar çalışan servise uygulandı (${d.components.embedding}, ${d.components.device}).`; setStatus(message,d.requiresEnrollment?'warn':'good'); details(d); } catch(e){ const reason=e.detail||e.error||'Bilinmeyen hata'; setStatus(`Ayarlar uygulanamadı: ${reason}. Önceki servis çalışmaya devam ediyor.`,'bad'); details(e); } };
document.getElementById('save').onclick=async()=>{ try { const d=await request('/v1/config/save','POST'); config=d.config; render(); setStatus(`Ayarlar uygulandı ve sonraki açılış için kaydedildi: ${d.path}`,'good'); details(d); } catch(e){ const reason=e.detail?(typeof e.detail==='string'?e.detail:e.detail.message||JSON.stringify(e.detail)):'Bilinmeyen hata'; setStatus(`Ayarlar kaydedilip uygulanamadı: ${reason}. Önceki servis çalışmaya devam ediyor.`,'bad'); details(e); } };
load();
</script>
</body>
</html>"""
