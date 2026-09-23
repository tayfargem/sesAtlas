# ruff: noqa: E501
"""Simple end-user web interface for local speaker recognition workflows."""

USER_UI_HTML = r"""<!doctype html>
<html lang="tr">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Ses Kimliği</title>
  <style>
    :root { color-scheme: dark; --bg:#07111f; --panel:#101d30; --panel2:#16263c; --line:#2a3d58; --text:#eef4fb; --muted:#9fb0c5; --accent:#49bdff; --accent2:#177db5; --good:#50d39a; --warn:#ffc963; --bad:#ff7585; }
    :root[data-theme="light"] { color-scheme:light; --bg:#f3f7fb; --panel:#fff; --panel2:#e8f0f8; --line:#c8d6e5; --text:#15243a; --muted:#5c6f85; --accent:#087db4; --accent2:#126da3; --good:#087a53; --warn:#9a6300; --bad:#bd3145; }
    * { box-sizing:border-box; }
    [hidden] { display:none !important; }
    body { margin:0; min-height:100vh; background:radial-gradient(circle at 12% 0,#173657 0,var(--bg) 38%); color:var(--text); font-family:Inter,ui-sans-serif,system-ui,sans-serif; }
    button,input,select { font:inherit; }
    header { position:sticky; top:0; z-index:10; display:flex; align-items:center; justify-content:space-between; gap:22px; padding:17px clamp(18px,4vw,54px); background:rgba(7,17,31,.9); border-bottom:1px solid var(--line); backdrop-filter:blur(16px); }
    .brand { display:flex; align-items:center; gap:12px; font-weight:800; }
    .logo { display:grid; place-items:center; width:38px; height:38px; border-radius:12px; background:linear-gradient(145deg,#35b8f9,#2257d7); box-shadow:0 8px 24px rgba(38,151,236,.25); }
    nav { display:flex; gap:7px; }
    nav a { color:var(--muted); padding:9px 13px; border-radius:10px; text-decoration:none; font-weight:700; font-size:14px; }
    nav a.active { color:white; background:var(--panel2); border:1px solid var(--line); }
    :root[data-theme="light"] nav a.active { color:var(--text); }
    .theme-toggle { width:38px;height:38px;border:1px solid var(--line);border-radius:10px;background:var(--panel2);color:var(--text);cursor:pointer;font-size:18px; }
    .shell { width:min(1120px,calc(100% - 32px)); margin:34px auto 70px; }
    .intro { display:flex; justify-content:space-between; align-items:end; gap:20px; margin-bottom:24px; }
    h1 { margin:0 0 7px; font-size:clamp(28px,4vw,43px); letter-spacing:-.035em; }
    .lead { margin:0; color:var(--muted); line-height:1.5; }
    .ready { white-space:nowrap; display:flex; align-items:center; gap:8px; color:var(--muted); font-size:13px; }
    .dot { width:9px; height:9px; border-radius:50%; background:var(--warn); box-shadow:0 0 0 4px rgba(255,201,99,.12); }
    .ready.good .dot { background:var(--good); box-shadow:0 0 0 4px rgba(80,211,154,.12); }
    .ready.bad .dot { background:var(--bad); }
    .modes { display:grid; grid-template-columns:repeat(3,1fr); gap:10px; margin-bottom:18px; }
    .mode { min-height:88px; padding:14px; text-align:left; color:var(--text); background:rgba(16,29,48,.75); border:1px solid var(--line); border-radius:14px; cursor:pointer; }
    .mode:hover { border-color:#477099; transform:translateY(-1px); }
    .mode.active { background:linear-gradient(145deg,rgba(32,112,164,.72),rgba(21,69,113,.72)); border-color:var(--accent); box-shadow:0 0 0 3px rgba(73,189,255,.08); }
    .mode strong { display:block; margin-bottom:5px; }
    .mode span { display:block; color:#b3c4d7; font-size:12px; line-height:1.35; }
    .workspace { display:grid; grid-template-columns:minmax(0,1.35fr) minmax(280px,.65fr); gap:18px; align-items:start; }
    .workspace.identify-layout { grid-template-columns:minmax(260px,.7fr) minmax(0,1.3fr); }
    .card { background:linear-gradient(145deg,rgba(18,34,55,.98),rgba(12,24,41,.98)); border:1px solid var(--line); border-radius:18px; box-shadow:0 22px 55px rgba(0,0,0,.2); }
    .card-head { padding:19px 21px 0; }
    .card h2 { margin:0 0 5px; font-size:19px; }
    .hint { color:var(--muted); font-size:13px; line-height:1.45; }
    form { padding:19px 21px 22px; }
    .fields { display:grid; grid-template-columns:1fr 1fr; gap:12px; margin-bottom:15px; }
    .field label { display:block; font-weight:700; font-size:13px; margin-bottom:7px; }
    .field small { display:block; color:var(--muted); margin-top:5px; line-height:1.3; }
    input[type=text] { width:100%; padding:11px 12px; color:var(--text); background:#081422; border:1px solid #3b506d; border-radius:10px; outline:none; }
    input[type=text]:focus { border-color:var(--accent); box-shadow:0 0 0 3px rgba(73,189,255,.1); }
    select,input[type=file].picker { width:100%; padding:10px 11px; color:var(--text); background:#081422; border:1px solid #3b506d; border-radius:10px; }
    select[multiple] { min-height:120px; }
    input[type=file].picker::file-selector-button { margin-right:10px; padding:7px 9px; color:var(--text); background:#173854; border:0; border-radius:7px; cursor:pointer; }
    .drop { display:grid; place-items:center; min-height:210px; padding:26px; text-align:center; border:2px dashed #42617f; border-radius:15px; background:rgba(7,18,32,.58); cursor:pointer; transition:.15s ease; }
    .drop:hover,.drop.drag { border-color:var(--accent); background:rgba(25,70,105,.32); }
    .upload-icon { display:grid; place-items:center; width:54px; height:54px; margin:0 auto 13px; border-radius:17px; color:#aee5ff; background:#173854; font-size:26px; }
    .drop strong { display:block; font-size:16px; }
    .drop p { margin:6px 0 0; color:var(--muted); font-size:13px; }
    .file-list { display:grid; gap:7px; margin-top:12px; }
    .file { display:flex; align-items:center; justify-content:space-between; gap:10px; padding:9px 11px; border-radius:9px; background:#0a1727; border:1px solid #273b55; font-size:13px; }
    .file span { min-width:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
    .file em { color:var(--muted); font-style:normal; white-space:nowrap; }
    .submit { width:100%; margin-top:16px; padding:13px; color:white; font-weight:800; border:1px solid #4bc7ff; border-radius:11px; background:linear-gradient(135deg,#0788c5,#1764bc); cursor:pointer; }
    .submit:hover { filter:brightness(1.12); }
    .submit:disabled { opacity:.55; cursor:wait; }
    .side { display:grid; gap:18px; }
    .result { min-height:220px; padding:20px; }
    .empty { min-height:180px; display:grid; place-items:center; text-align:center; color:var(--muted); line-height:1.5; }
    .result-state { display:inline-flex; padding:5px 9px; border-radius:999px; font-size:12px; font-weight:800; background:rgba(80,211,154,.12); color:var(--good); }
    .result-state.warn { color:var(--warn); background:rgba(255,201,99,.12); }
    .result-state.bad { color:var(--bad); background:rgba(255,117,133,.12); }
    .identity { margin:13px 0 3px; font-size:27px; font-weight:850; overflow-wrap:anywhere; }
    .score-visual { display:flex; align-items:center; gap:14px; margin:16px 0 7px; }
    .score-ring { --score:0; position:relative; display:grid; place-items:center; width:94px; height:94px; flex:0 0 94px; border-radius:50%; background:conic-gradient(var(--accent) calc(var(--score) * 1%),#24364e 0); box-shadow:0 9px 28px rgba(0,0,0,.22); }
    .score-ring::before { content:""; position:absolute; inset:8px; border-radius:50%; background:#0d1a2b; }
    .score-number { position:relative; z-index:1; text-align:center; font-size:24px; font-weight:900; letter-spacing:-.04em; }
    .score-number small { display:block; margin-top:-2px; color:var(--muted); font-size:10px; font-weight:700; letter-spacing:0; }
    .score-copy strong { display:block; margin-bottom:5px; font-size:15px; }
    .score-copy span { display:block; color:var(--muted); font-size:12px; line-height:1.45; }
    .metric { display:flex; justify-content:space-between; gap:12px; padding:10px 0; border-bottom:1px solid rgba(42,61,88,.65); font-size:13px; }
    .metric:last-child { border-bottom:0; }
    .metric span:first-child { color:var(--muted); }
    .speaker-result { padding:12px 0; border-bottom:1px solid var(--line); }
    .speaker-result:last-child { border-bottom:0; }
    .metric-results { display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-top:12px; }
    .metric-result { padding:14px;border:1px solid var(--line);border-radius:13px;background:var(--panel2); }
    .metric-result .identity { font-size:20px; }
    .nearest { margin:6px 0;color:var(--muted);font-size:12px; }
    :root[data-theme="light"] body { background:radial-gradient(circle at 12% 0,#d8ebfa,var(--bg) 38%); }
    :root[data-theme="light"] header { background:rgba(255,255,255,.9); }
    :root[data-theme="light"] .card,:root[data-theme="light"] .mode { background:var(--panel); }
    :root[data-theme="light"] input[type=text],:root[data-theme="light"] select,:root[data-theme="light"] input[type=file].picker,:root[data-theme="light"] .drop,:root[data-theme="light"] .file,:root[data-theme="light"] .speaker-chip { background:#f7fafc;color:var(--text); }
    details { margin-top:14px; }
    summary { color:var(--muted); cursor:pointer; font-size:12px; }
    pre { max-height:260px; overflow:auto; padding:11px; color:#bcd0e4; background:#06101c; border-radius:9px; white-space:pre-wrap; overflow-wrap:anywhere; font-size:11px; }
    .speakers { padding:19px 20px; }
    .speaker-list { display:flex; flex-wrap:wrap; gap:7px; margin-top:12px; }
    .speaker-chip { padding:7px 9px; border:1px solid var(--line); background:#0a1727; border-radius:999px; color:#cbd8e7; font-size:12px; }
    .message { display:none; margin-top:12px; padding:11px 12px; border-radius:10px; color:var(--bad); background:rgba(255,117,133,.1); border:1px solid rgba(255,117,133,.3); font-size:13px; line-height:1.4; }
    @media(max-width:850px){ .modes{grid-template-columns:1fr 1fr}.workspace,.workspace.identify-layout{grid-template-columns:1fr}.side{grid-template-columns:1fr 1fr}.intro{align-items:start} }
    @media(max-width:590px){ header{align-items:flex-start;flex-direction:column}.shell{margin-top:24px}.intro{display:block}.ready{margin-top:13px}.modes{grid-template-columns:1fr}.fields,.side,.metric-results{grid-template-columns:1fr}.drop{min-height:180px} }
  </style><link rel="stylesheet" href="/ui/theme.css"><script defer src="/ui/theme.js"></script>
</head>
<body>
  <header>
    <div class="brand"><span class="logo">◉</span><span>Ses Kimliği</span></div>
    <nav><a class="active" href="/ui">Ses İşlemleri</a><a href="/ui/dashboard">Dashboard</a><a href="/ui/data">Veri Kaynakları</a><a href="/ui/speakers">Konuşmacılar</a><a href="/ui/architecture">Sistem Mimarisi</a><a href="/ui/settings">Ayarlar</a><button id="themeToggle" class="theme-toggle" type="button" title="Temayı değiştir" aria-label="Temayı değiştir">◐</button></nav>
  </header>
  <main class="shell">
    <div class="intro">
      <div><h1>Ses dosyanızla ne yapmak istersiniz?</h1><p class="lead">İşlemi seçin, ses dosyasını ekleyin ve sonucu tek ekranda görün.</p></div>
      <div id="ready" class="ready"><span class="dot"></span><span>Servis kontrol ediliyor…</span></div>
    </div>
    <div class="modes" role="tablist" aria-label="İşlem türü">
      <button class="mode active" type="button" data-mode="identify"><strong>Kişiyi Tanı</strong><span>Sesin kayıtlı kişilerden kime ait olduğunu bulur.</span></button>
      <button class="mode" type="button" data-mode="enroll"><strong>Konuşmacı Kaydet</strong><span>Bir kişiyi referans sesleriyle sisteme ekler.</span></button>
      <button class="mode" type="button" data-mode="bulk"><strong>Toplu Kayıt</strong><span>Klasör yapısı veya CSV ile birden fazla kişiyi ekler.</span></button>
      <button class="mode" type="button" data-mode="register"><strong>Kaydı Kaydet</strong><span>Tek kaydı diyarlaşıp her konuşmacıyı ayrı ayrı kaydeder.</span></button>
      <button class="mode" type="button" data-mode="verify"><strong>Kimlik Doğrula</strong><span>Sesin belirtilen kişiye ait olup olmadığını sınar.</span></button>
      <button class="mode" type="button" data-mode="process"><strong>Çoklu Konuşmacı</strong><span>Ses içindeki konuşmacıları ve bölümleri analiz eder.</span></button>
      <button class="mode" type="button" data-mode="emotion"><strong>Duygu Analizi</strong><span>Akustik duygu ve türetilmiş sentiment skorlarını gösterir.</span></button>
      <button class="mode" type="button" data-mode="transcribe"><strong>Konuşmayı Metne Çevir</strong><span>Türkçe konuşmayı seçili STT modeliyle yazıya dönüştürür.</span></button>
    </div>
    <div class="workspace">
      <section class="card">
        <div class="card-head"><h2 id="formTitle">Kişiyi tanı</h2><div id="formHint" class="hint">Tek konuşmacı içeren bir ses dosyası yükleyin.</div></div>
        <form id="workForm">
          <div id="identityFields" class="fields" hidden>
            <div class="field"><label for="speakerId">Konuşmacı kimliği</label><input id="speakerId" type="text" autocomplete="off" list="speakerOptions" placeholder="Örn. person_001"><datalist id="speakerOptions"></datalist><small id="speakerHelp">Kayıtlı kimliği yazarsanız o kişiye eklenir; yeni bir ad yazarsanız benzersiz kimlik otomatik üretilir.</small></div>
            <div id="displayField" class="field" hidden><label for="displayName">Görünen ad <span class="hint">(isteğe bağlı)</span></label><input id="displayName" type="text" autocomplete="off" placeholder="Örn. Example Speaker"><small>Sonuçlarda okunabilir bir ad tutmak için.</small></div>
          </div>
          <div id="bulkFields" class="fields" hidden>
            <div class="field"><label for="batchOrigin">Veri girişi</label><select id="batchOrigin"><option value="upload">Bilgisayardan klasör/CSV</option><option value="source">Kayıtlı veri kaynağı</option></select><small>Kayıtlı kaynak sunucudaki dosyaları yeniden yüklemeden kullanır.</small></div>
            <div class="field"><label for="batchSource">Toplu kayıt biçimi</label><select id="batchSource"><option value="directory">Kullanıcı klasörleri</option><option value="manifest">CSV manifesti</option></select><small>Klasör adları kullanıcı kimliği olarak kullanılır.</small></div>
            <div id="batchManifestField" class="field" hidden><label for="batchManifest">CSV manifesti</label><input id="batchManifest" class="picker" type="file" accept=".csv,text/csv"><small>speaker_id, path ve isteğe bağlı display_name sütunları.</small></div>
            <div id="batchDataSourceField" class="field" hidden><label for="batchDataSource">Veri kaynağı</label><select id="batchDataSource"></select><small>Veri Kaynakları ekranında etkin olan kaynaklar.</small></div>
            <div id="batchSelectionField" class="field" hidden><label for="batchSelection">Kişi seçimi</label><select id="batchSelection"><option value="all">Tüm kişiler</option><option value="count">İlk belirli sayıda kişi</option><option value="selected">Listeden seç</option></select><small>Kaynak içeriğini kontrollü şekilde kaydedin.</small></div>
            <div id="batchLimitField" class="field" hidden><label for="batchLimit">Kişi sayısı</label><input id="batchLimit" type="number" min="1" value="10"><small>Alfabetik sıradaki ilk kişi sayısı.</small></div>
            <div id="batchSpeakersField" class="field" hidden><label for="batchSpeakers">Tespit edilen kişiler</label><select id="batchSpeakers" multiple></select><small>Ctrl/Cmd ile birden çok kişi seçebilirsiniz.</small></div>
          </div>
          <div id="sourceAudioFields" class="fields">
            <div class="field"><label for="audioOrigin">Ses kaynağı</label><select id="audioOrigin"><option value="upload">Dosya yükle</option><option value="source">Kayıtlı veri kaynağı</option></select><small>Tekil işlemlerde kayıtlı klasörden ses seçilebilir.</small></div>
            <div id="audioDataSourceField" class="field" hidden><label for="audioDataSource">Veri kaynağı</label><select id="audioDataSource"></select></div>
            <div id="sourceAudioFileField" class="field" hidden><label for="sourceAudioFile">Ses dosyası</label><select id="sourceAudioFile"></select><small><button id="playSourceFile" type="button" style="padding:4px 10px;border:1px solid var(--line);border-radius:8px;background:var(--panel2);color:var(--text);cursor:pointer">▶ Seçilen kaydı dinle</button></small></div>
          </div>
          <div id="metricField" class="field">
            <label for="matchingMetric">Eşleştirme metriği</label>
            <select id="matchingMetric"><option value="">Global varsayılan</option><option value="hybrid">Hibrit (önerilen)</option><option value="cosine">Cosine</option><option value="l2">L2</option><option value="hamming">Hamming</option></select>
            <small>Bu işlem için global ayarı geçici olarak değiştirir.</small>
          </div>
          <label id="drop" class="drop" for="audioFiles">
            <input id="audioFiles" type="file" accept="audio/*,.wav,.flac,.mp3,.ogg,.m4a" hidden>
            <span><span class="upload-icon">↥</span><strong id="dropTitle">Ses dosyası seçin veya buraya sürükleyin</strong><p id="dropHelp">WAV veya FLAC önerilir · En fazla 25 saniye</p></span>
          </label>
          <div id="folderPickerField" class="field" hidden><label for="folderPicker">Ses ana klasörü</label><input id="folderPicker" class="picker" type="file" accept="audio/*,.wav,.flac,.mp3,.ogg,.m4a" webkitdirectory directory multiple><small>Klasör içindeki alt klasörler konuşmacı kimliği olur.</small></div>
          <div id="fileList" class="file-list"></div>
          <div id="message" class="message"></div>
          <button id="submit" class="submit" type="submit">Sesi Tanı</button>
        </form>
      </section>
      <aside class="side">
        <section class="card result" aria-live="polite"><h2>Sonuç</h2><div id="result"><div class="empty">İşlem sonucu burada görünecek.</div></div></section>
        <section class="card speakers"><h2>Kayıtlı konuşmacılar</h2><div id="speakerCount" class="hint">Yükleniyor…</div><div id="speakerList" class="speaker-list"></div></section>
      </aside>
    </div>
  </main>
<script>
const modeInfo={
  identify:{title:'Kişiyi tanı',hint:'Tek konuşmacı içeren bir ses dosyası yükleyin.',button:'Sesi Tanı',multiple:false,needsId:false},
  enroll:{title:'Konuşmacı kaydet',hint:'Tek veya birden fazla dosyada toplam 20 saniye–5 dakika gerçek konuşma sağlayın.',button:'Konuşmacıyı Kaydet',multiple:true,needsId:true},
  register:{title:'Kaydı kaydet',hint:'Tek bir ses kaydı diyarlaşır; her konuşmacı kayıt türevli kimliklerle (`544111_s1`, ...) kaydedilir. Tek konuşmacı çıkarsa düz kimlik kullanılır.',button:'Kaydı Kaydet',multiple:false,needsId:false},
  bulk:{title:'Toplu konuşmacı kaydı',hint:'Kullanıcı klasörlerini veya CSV ile eşleşen ses klasörünü seçin.',button:'Toplu Kaydı Başlat',multiple:true,needsId:false},
  verify:{title:'Kimlik doğrula',hint:'Sesin belirttiğiniz kayıtlı konuşmacıya ait olup olmadığını kontrol edin.',button:'Kimliği Doğrula',multiple:false,needsId:true},
  process:{title:'Çoklu konuşmacı analizi',hint:'Kanal ayrımı veya diarization ayarlarına göre tüm konuşmacıları analiz edin.',button:'Sesi Analiz Et',multiple:false,needsId:false},
  emotion:{title:'Akustik duygu analizi',hint:'Duygu sınıfları sesin akustik özelliklerinden çıkarılır; psikolojik teşhis veya metin sentiment analizi değildir.',button:'Duyguyu Analiz Et',multiple:false,needsId:false},
  transcribe:{title:'Türkçe konuşmayı metne çevir',hint:'Ayarlar ekranında etkinleştirilen STT modeli kullanılır; sonuç TXT ve JSON olarak da saklanır.',button:'Metne Çevir',multiple:false,needsId:false}
};
let mode='identify', selectedFiles=[], speakers=[], dataSources=[], sourceInventory=[], lastSourceRef=null, lastPlaybackToken=null;
const $=id=>document.getElementById(id);
function escapeHtml(value){return String(value??'').replace(/[&<>'"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;',"'":'&#39;','"':'&quot;'}[c]));}
function setMode(value){
  mode=value; const info=modeInfo[mode];
  document.querySelector('.workspace').classList.toggle('identify-layout',mode==='identify');
  document.querySelectorAll('.mode').forEach(button=>button.classList.toggle('active',button.dataset.mode===mode));
  $('formTitle').textContent=info.title; $('formHint').textContent=info.hint; $('submit').textContent=info.button;
  $('identityFields').hidden=!info.needsId; $('displayField').hidden=!['enroll','register'].includes(mode);
  $('bulkFields').hidden=mode!=='bulk';
  $('sourceAudioFields').hidden=['bulk','enroll','register'].includes(mode);
  $('metricField').hidden=!['verify','process'].includes(mode);
  $('audioFiles').multiple=info.multiple; selectedFiles=[]; $('audioFiles').value=''; renderFiles(); clearMessage();
  if(mode==='bulk'){$('audioFiles').setAttribute('webkitdirectory','');$('audioFiles').setAttribute('directory','');}
  else {$('audioFiles').removeAttribute('webkitdirectory');$('audioFiles').removeAttribute('directory');}
  $('dropTitle').textContent=mode==='bulk'?'Kullanıcı klasörlerini içeren ana klasörü seçin':info.multiple?'Ses dosyalarını seçin veya buraya sürükleyin':'Ses dosyası seçin veya buraya sürükleyin';
  $('dropHelp').textContent=mode==='bulk'?'Ana klasörün altında bir klasör = bir kullanıcı':mode==='enroll'?'Dosya sayısı serbest · Toplam konuşma 20 saniye–5 dakika':'WAV veya FLAC önerilir';
  updateBulkControls();
  updateAudioOrigin();
}
function updateBulkControls(){
  const registered=mode==='bulk'&&$('batchOrigin').value==='source';
  const manifest=$('batchSource').value==='manifest';
  $('batchSource').parentElement.hidden=registered;
  $('batchManifestField').hidden=mode!=='bulk'||registered||!manifest;
  $('batchDataSourceField').hidden=!registered;
  $('batchSelectionField').hidden=!registered;
  $('batchLimitField').hidden=!registered||$('batchSelection').value!=='count';
  $('batchSpeakersField').hidden=!registered||$('batchSelection').value!=='selected';
  $('drop').hidden=mode==='bulk'||(mode!=='enroll'&&$('audioOrigin').value==='source');
  $('folderPickerField').hidden=mode!=='bulk'||registered;
  if(mode==='bulk'){$('formHint').textContent=registered?'Kayıtlı kaynaktan tüm kişileri, belirli sayıyı veya seçtiklerinizi doğrudan kaydedin.':manifest?'CSV manifestini ve CSV yollarının bağlı olduğu ses ana klasörünü seçin.':'Ana klasörün hemen altında her kullanıcı için ayrı bir klasör bulunmalıdır.';}
}
function updateAudioOrigin(){const registered=!$('sourceAudioFields').hidden&&$('audioOrigin').value==='source';$('audioDataSourceField').hidden=!registered;$('sourceAudioFileField').hidden=!registered;$('drop').hidden=mode==='bulk'||registered;if(registered&&$('audioDataSource').value)loadSourceAudioInventory();}
function sourceOptions(folderOnly=false){const options=dataSources.filter(s=>s.enabled&&s.managed!==false&&(!folderOnly||s.sourceType==='folder'));const empty=folderOnly?'Kullanılabilir klasör kaynağı yok':'Kullanılabilir veri kaynağı yok';return options.length?options.map(s=>`<option value="${escapeHtml(s.id)}">${escapeHtml(s.name)} · ${escapeHtml(s.sourceType)}</option>`).join(''):`<option value="" selected disabled>${empty}</option>`}
async function loadDataSources(){try{const data=await parseResponse(await fetch('/v1/data-sources'));dataSources=data.sources||[];$('batchDataSource').innerHTML=sourceOptions();$('audioDataSource').innerHTML=sourceOptions(true);if($('batchDataSource').value)await loadBatchInventory();if($('audioDataSource').value)await loadSourceAudioInventory();}catch(e){showMessage(`Veri kaynakları alınamadı: ${e.message}`)}}
async function loadBatchInventory(){const id=$('batchDataSource').value;sourceInventory=[];$('batchSpeakers').innerHTML='';if(!id)return;const data=await parseResponse(await fetch(`/v1/data-sources/${id}/inventory`));sourceInventory=data.items||[];$('batchSpeakers').innerHTML=sourceInventory.map(s=>`<option value="${escapeHtml(s.speakerId)}">${escapeHtml(s.displayName||s.speakerId)} · ${s.fileCount??s.profileCount??0}</option>`).join('')}
async function loadSourceAudioInventory(){const id=$('audioDataSource').value;$('sourceAudioFile').innerHTML='';if(!id)return;const data=await parseResponse(await fetch(`/v1/data-sources/${id}/inventory`));const files=(data.items||[]).flatMap(s=>(s.files||[]).map(path=>({path,speaker:s.speakerId})));$('sourceAudioFile').innerHTML=files.length?files.map(item=>`<option value="${escapeHtml(item.path)}">${escapeHtml(item.speaker)} · ${escapeHtml(item.path)}</option>`).join(''):'<option value="" selected disabled>Kaynakta ses dosyası yok</option>'}
function renderFiles(){
  $('fileList').innerHTML=selectedFiles.map(file=>`<div class="file"><span>♪ ${escapeHtml(file.webkitRelativePath||file.name)}</span><em>${(file.size/1024/1024).toFixed(2)} MB</em></div>`).join('');
}
function setFiles(files){ const incoming=[...files]; selectedFiles=modeInfo[mode].multiple?incoming:incoming.slice(0,1); renderFiles(); clearMessage(); }
function showMessage(text){ $('message').textContent=text; $('message').style.display='block'; }
function clearMessage(){ $('message').style.display='none'; $('message').textContent=''; }
function playSourceFile(){const id=$('audioDataSource').value,path=$('sourceAudioFile').value;if(!id||!path||!window.sesatlasPlayer)return;sesatlasPlayer.play('/v1/data-sources/'+encodeURIComponent(id)+'/audio?path='+encodeURIComponent(path),'Seçilen kayıt');}
function playOriginal(){if(!window.sesatlasPlayer)return;if(lastSourceRef){sesatlasPlayer.play('/v1/data-sources/'+encodeURIComponent(lastSourceRef.id)+'/audio?path='+encodeURIComponent(lastSourceRef.path),lastSourceRef.path);}else if(lastPlaybackToken){sesatlasPlayer.playUploaded(lastPlaybackToken,'Yüklenen ses');}}
function originalPlayButton(){if(!lastSourceRef&&!lastPlaybackToken)return '';const label=lastSourceRef?lastSourceRef.path:'Yüklenen ses dosyası';return `<div style="margin:10px 0"><button type="button" onclick="playOriginal()" style="padding:8px 12px;border:1px solid var(--accent);border-radius:9px;background:rgba(73,189,255,.12);color:var(--accent);cursor:pointer;font-weight:700">▶ Orijinal sesi dinle · ${escapeHtml(label)}</button></div>`;}
function stateBadge(text,kind=''){return `<span class="result-state ${kind}">${escapeHtml(text)}</span>`;}
function score(value){return value==null?'—':Number(value).toFixed(4);}
function scoreVisual(value){
  if(value==null)return '<div class="metric"><span>Benzerlik skoru</span><strong>—</strong></div>';
  const raw=Number(value), points=Math.max(0,Math.min(100,raw*100));
  return `<div class="score-visual"><div class="score-ring" style="--score:${points.toFixed(1)}"><div class="score-number">${points.toFixed(1)}<small>puan</small></div></div><div class="score-copy"><strong>Benzerlik puanı</strong><span>Ham skor: ${raw.toFixed(4)}</span><span>0–100 sunum ölçeğidir; olasılık değildir.</span></div></div>`;
}
function technical(data){return `<details><summary>Teknik ayrıntıları göster</summary><pre>${escapeHtml(JSON.stringify(data,null,2))}</pre></details>`;}
function speakerBlock(item){
  const matched=item.decision==='MATCH'; const name=item.identity||(item.speakerLabel?`${item.speakerLabel} · Bilinmiyor`:'Bilinmiyor');
  const nearest=!matched&&item.candidates?.length?`<div class="nearest">En yakın: <strong>${escapeHtml(item.candidates[0].speakerId)}</strong> · ${score(item.candidates[0].score)}</div>`:'';
  return `<div class="speaker-result">${stateBadge(matched?'EŞLEŞTİ':'BİLİNMİYOR',matched?'':'warn')}<div class="identity">${escapeHtml(name)}</div>${nearest}${scoreVisual(item.similarity)}<div class="metric"><span>Metrik</span><strong>${escapeHtml(item.metric||'cosine')}</strong></div>${item.referenceEvidence!=null?`<div class="metric"><span>Reference kanıtı</span><strong>${score(item.referenceEvidence)}</strong></div><div class="metric"><span>Centroid kanıtı</span><strong>${score(item.centroidEvidence)}</strong></div><div class="metric"><span>Aday havuzu</span><strong>${item.candidatePoolSize}</strong></div>`:''}${item.speechDurationSeconds!=null?`<div class="metric"><span>Konuşma süresi</span><strong>${Number(item.speechDurationSeconds).toFixed(2)} sn</strong></div>`:''}</div>`;
}
function metricResult(item){const matched=item.decision==='MATCH',nearest=item.candidates?.[0];return `<article class="metric-result">${stateBadge(matched?'EŞLEŞTİ':'BİLİNMİYOR',matched?'':'warn')}<div class="identity">${escapeHtml(item.metric)}</div><div class="metric"><span>Sonuç</span><strong>${escapeHtml(item.identity||'Bilinmiyor')}</strong></div><div class="metric"><span>Skor</span><strong>${score(item.similarity)}</strong></div>${!matched&&nearest?`<div class="nearest">En yakın eşleşme: <strong>${escapeHtml(nearest.speakerId)}</strong> · ${score(nearest.score)}</div>`:''}</article>`}
const emotionNames={angry:'Öfkeli',disgusted:'Tiksinmiş',fearful:'Korkulu',happy:'Mutlu',neutral:'Nötr',other:'Diğer',sad:'Üzgün',surprised:'Şaşırmış',unknown:'Bilinmiyor'};
const sentimentNames={positive:'Pozitif',negative:'Negatif',neutral:'Nötr',uncertain:'Belirsiz'};
function emotionBlock(track){const s=track.summary;if(!s)return `<div class="speaker-result">${stateBadge('YETERSİZ KONUŞMA','warn')}<div class="identity">${escapeHtml(track.speakerLabel)}</div></div>`;const scores=Object.entries(s.emotionScores||{}).sort((a,b)=>b[1]-a[1]);return `<div class="speaker-result">${stateBadge(sentimentNames[s.dominantSentiment]||s.dominantSentiment,s.dominantSentiment==='negative'?'bad':s.dominantSentiment==='uncertain'?'warn':'')}<div class="identity">${escapeHtml(track.speakerLabel)} · ${escapeHtml(emotionNames[s.dominantEmotion]||s.dominantEmotion)}</div><div class="metric"><span>Baskın duygu skoru</span><strong>${(Number(s.dominantEmotionScore)*100).toFixed(1)}%</strong></div>${scores.map(([name,value])=>`<div class="metric"><span>${escapeHtml(emotionNames[name]||name)}</span><strong>${(Number(value)*100).toFixed(1)}%</strong></div>`).join('')}<div class="hint">Sentiment, duygu skorlarından türetilmiş kaba bir özettir.</div></div>`;}
function renderResult(data){
  let html='';
  if(mode==='identify') html=data.results?`${stateBadge('4 METRİK')}<div class="metric-results">${data.results.map(metricResult).join('')}</div>`:speakerBlock(data);
  else if(mode==='enroll') html=`${stateBadge('KAYDEDİLDİ')}<div class="identity">${escapeHtml(data.speakerId)}</div><div class="metric"><span>Toplam konuşma</span><strong>${Number(data.speechDurationSeconds).toFixed(2)} sn</strong></div><div class="metric"><span>Dosya sayısı</span><strong>${data.referenceCount}</strong></div><div class="metric"><span>Model</span><strong>${escapeHtml(data.embeddingModel)}</strong></div>`;
  else if(mode==='bulk'){const items=data.items||[];html=`${stateBadge(data.status,data.failedCount?'warn':'')}<div class="metric"><span>Toplam kullanıcı</span><strong>${data.totalSpeakers}</strong></div><div class="metric"><span>Kaydedilen</span><strong>${data.enrolledCount}</strong></div><div class="metric"><span>Başarısız</span><strong>${data.failedCount}</strong></div>${items.map(item=>`<div class="speaker-result">${stateBadge(item.status,item.status==='FAILED'?'bad':'')}<div class="identity">${escapeHtml(item.displayName||item.speakerId)}</div><div class="metric"><span>Dosya sayısı</span><strong>${item.fileCount}</strong></div>${item.speechDurationSeconds!=null?`<div class="metric"><span>Toplam konuşma</span><strong>${Number(item.speechDurationSeconds).toFixed(2)} sn</strong></div>`:''}${item.error?`<div class="hint">${escapeHtml(item.error)}</div>`:''}</div>`).join('')}`;}
  else if(mode==='verify'){const accepted=data.decision==='ACCEPT';html=`${stateBadge(accepted?'DOĞRULANDI':'REDDEDİLDİ',accepted?'':'bad')}<div class="identity">${escapeHtml(data.speakerId)}</div>${scoreVisual(data.similarity)}<div class="metric"><span>Metrik</span><strong>${escapeHtml(data.metric||'cosine')}</strong></div><div class="metric"><span>Reference kanıtı</span><strong>${score(data.referenceEvidence)}</strong></div><div class="metric"><span>Centroid kanıtı</span><strong>${score(data.centroidEvidence)}</strong></div><div class="metric"><span>Karar eşiği (ham skor)</span><strong>${score(data.threshold)}</strong></div>`;}
  else if(mode==='emotion'){const tracks=data.tracks||[];html=`${stateBadge(`${tracks.length} AKIŞ`)}${tracks.length?tracks.map(emotionBlock).join(''):'<div class="empty">Analiz edilebilir konuşma bulunamadı.</div>'}`;}
  else if(mode==='transcribe'){const t=data.transcript||{},segments=t.segments||[];html=`${stateBadge('METNE ÇEVRİLDİ')}<div class="identity">${escapeHtml(t.text||'Metin üretilemedi')}</div><div class="metric"><span>Model</span><strong>${escapeHtml(t.modelName||'—')}</strong></div><div class="metric"><span>İşlem süresi</span><strong>${Number(t.processingTimeSeconds||0).toFixed(3)} sn</strong></div><div class="metric"><span>Segment</span><strong>${segments.length}</strong></div><div class="hint">Çıktı: ${escapeHtml(data.artifacts?.textPath||'—')}</div>`;}
  else if(mode==='register'){const items=data.personas||[],enrolled=items.filter(i=>i.status==='ENROLLED').length;html=`${stateBadge(data.splitApplied?'KONUŞMACILARA BÖLÜNDÜ':'TEK KONUŞMACI',data.warnings?.length?'warn':'')}<div class="identity">${escapeHtml(data.recordingId)}</div><div class="metric"><span>Tespit edilen konuşmacı</span><strong>${data.detectedSpeakerCount}</strong></div><div class="metric"><span>Kaydedilen</span><strong>${enrolled} / ${items.length||data.detectedSpeakerCount}</strong></div><div class="metric"><span>Toplam konuşma</span><strong>${Number(data.totalSpeechSeconds).toFixed(2)} sn</strong></div>${items.map(item=>`<div class="speaker-result">${stateBadge(item.status,item.status==='SKIPPED'?'warn':'')}<div class="identity">${escapeHtml(item.speakerId||`Konuşmacı ${item.personaIndex}`)}</div><div class="metric"><span>Konuşma süresi</span><strong>${Number(item.speechDurationSeconds).toFixed(2)} sn</strong></div>${(item.warnings||[]).map(w=>`<div class="hint">${escapeHtml(w)}</div>`).join('')}</div>`).join('')}${(data.warnings||[]).map(w=>`<div class="hint">${escapeHtml(w)}</div>`).join('')}`;}
  else {const list=data.speakers||[];html=`${stateBadge(`${list.length} KONUŞMACI`)}${list.length?list.map(speakerBlock).join(''):'<div class="empty">Konuşmacı bulunamadı.</div>'}`;}
  $('result').innerHTML=originalPlayButton()+html+technical(data);
}
async function parseResponse(response){let data;try{data=await response.json();}catch{data={detail:'Sunucudan okunamayan bir yanıt geldi.'};}if(!response.ok)throw new Error(typeof data.detail==='string'?data.detail:JSON.stringify(data.detail||data));return data;}
async function loadStatus(){
  try{const response=await fetch('/ready');const data=await response.json();const ready=response.ok;$('ready').className=`ready ${ready?'good':'bad'}`;$('ready').querySelector('span:last-child').textContent=ready?`Hazır · ${data.components?.embedding||'model'}`:'Servis hazır değil';}
  catch{$('ready').className='ready bad';$('ready').querySelector('span:last-child').textContent='Sunucuya ulaşılamıyor';}
}
async function loadSpeakers(){
  try{const response=await fetch('/v1/speakers');const data=await parseResponse(response);speakers=data.speakers||[];$('speakerCount').textContent=speakers.length?`${speakers.length} kişi kayıtlı`:'Henüz konuşmacı kaydı yok';$('speakerList').innerHTML=speakers.slice(0,12).map(s=>`<span class="speaker-chip">${escapeHtml(s.displayName||s.externalId)}</span>`).join('')+(speakers.length>0?' <a href="/ui/speakers" style="color:var(--accent);font-weight:700;text-decoration:none">Tümünü yönet →</a>':'');$('speakerOptions').innerHTML=speakers.map(s=>`<option value="${escapeHtml(s.externalId)}">${escapeHtml(s.displayName||'')}</option>`).join('');}
  catch(e){$('speakerCount').textContent='Liste alınamadı';}
}
document.querySelectorAll('.mode').forEach(button=>button.onclick=()=>setMode(button.dataset.mode));
$('audioFiles').onchange=event=>setFiles(event.target.files);
$('folderPicker').onchange=event=>setFiles(event.target.files);
$('batchOrigin').onchange=()=>{selectedFiles=[];$('folderPicker').value='';renderFiles();clearMessage();updateBulkControls();if($('batchOrigin').value==='source')loadBatchInventory()};
$('batchSource').onchange=()=>{selectedFiles=[];$('folderPicker').value='';$('batchManifest').value='';renderFiles();clearMessage();updateBulkControls();};
$('batchSelection').onchange=updateBulkControls;
$('batchDataSource').onchange=loadBatchInventory;
$('audioOrigin').onchange=updateAudioOrigin;
$('audioDataSource').onchange=loadSourceAudioInventory;
$('playSourceFile').onclick=playSourceFile;
$('batchManifest').onchange=()=>clearMessage();
['dragenter','dragover'].forEach(name=>$('drop').addEventListener(name,event=>{event.preventDefault();$('drop').classList.add('drag');}));
['dragleave','drop'].forEach(name=>$('drop').addEventListener(name,event=>{event.preventDefault();$('drop').classList.remove('drag');}));
$('drop').addEventListener('drop',event=>setFiles(event.dataTransfer.files));
$('workForm').onsubmit=async event=>{
  event.preventDefault();clearMessage();const info=modeInfo[mode];const speakerId=$('speakerId').value.trim();
  const registeredBulk=mode==='bulk'&&$('batchOrigin').value==='source';
  const registeredAudio=!['bulk','enroll','register'].includes(mode)&&$('audioOrigin').value==='source';
  if(!registeredBulk&&!registeredAudio&&!selectedFiles.length){showMessage(mode==='bulk'?'Lütfen ses ana klasörünü seçin.':'Lütfen önce bir ses dosyası seçin.');return;}
  if(info.needsId&&!speakerId){showMessage('Lütfen konuşmacı kimliğini girin.');return;}
  if(mode==='bulk'&&!registeredBulk&&$('batchSource').value==='manifest'&&!$('batchManifest').files.length){showMessage('Lütfen CSV manifestini seçin.');return;}
  if(registeredBulk&&!$('batchDataSource').value){showMessage('Lütfen bir veri kaynağı seçin.');return;}
  if(registeredAudio&&(!$('audioDataSource').value||!$('sourceAudioFile').value)){showMessage('Lütfen veri kaynağı ve ses dosyası seçin.');return;}
  const form=new FormData();let endpoint;
  if(mode==='enroll'){endpoint='/v1/enrollment';const knownId=speakers.some(s=>s.externalId===speakerId);form.append('speaker_id',speakerId);if(!knownId)form.append('mode','newPerson');if($('displayName').value.trim())form.append('display_name',$('displayName').value.trim());selectedFiles.forEach(file=>form.append('audio_files',file));}
  else if(mode==='register'){endpoint='/v1/enrollment/recording';if($('displayName').value.trim())form.append('display_name',$('displayName').value.trim());form.append('audio_file',selectedFiles[0]);}
  else if(mode==='bulk'){endpoint='/v1/enrollment/batch';form.append('source_type',$('batchSource').value);if($('batchSource').value==='manifest')form.append('manifest_file',$('batchManifest').files[0]);selectedFiles.forEach(file=>{const parts=(file.webkitRelativePath||file.name).replaceAll('\\','/').split('/').filter(Boolean);const relativePath=parts.length>1?parts.slice(1).join('/'):parts[0];form.append('audio_files',file,file.name);form.append('relative_paths',relativePath);});}
  else {endpoint=mode==='identify'?'/v1/identify':mode==='verify'?'/v1/verify':mode==='emotion'?'/v1/emotion':mode==='transcribe'?'/v1/transcribe':'/v1/process';if(mode==='verify')form.append('speaker_id',speakerId);if(mode==='identify')form.append('all_metrics','true');else if(['verify','process'].includes(mode)&&$('matchingMetric').value)form.append('metric',$('matchingMetric').value);form.append('audio_file',selectedFiles[0]);}
  $('submit').disabled=true;$('submit').textContent='İşleniyor…';$('result').innerHTML='<div class="empty">Ses analiz ediliyor. İlk model yüklemesi biraz sürebilir…</div>';
  let responsePromise;
  if(registeredBulk){const selection=$('batchSelection').value;responsePromise=fetch(`/v1/data-sources/${$('batchDataSource').value}/enroll`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({selection,limit:Number($('batchLimit').value),speakerIds:[...$('batchSpeakers').selectedOptions].map(x=>x.value)})});}
  else if(registeredAudio){responsePromise=fetch(`/v1/data-sources/${$('audioDataSource').value}/process`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({operation:mode,relativePath:$('sourceAudioFile').value,speakerId,metric:$('matchingMetric').value||null})});}
  else{responsePromise=fetch(endpoint,{method:'POST',body:form});}
  const settleWork=async()=>{try{const response=await responsePromise;const data=await parseResponse(response);lastSourceRef=registeredAudio?{id:$('audioDataSource').value,path:$('sourceAudioFile').value}:null;lastPlaybackToken=(!registeredAudio&&data&&data.playbackToken)?data.playbackToken:null;renderResult(data);if(mode==='enroll'||mode==='bulk'||mode==='register')await loadSpeakers();}
  catch(error){showMessage(error.message);$('result').innerHTML=`<div class="empty">İşlem tamamlanamadı.<br>${escapeHtml(error.message)}</div>`;}
  finally{$('submit').disabled=false;$('submit').textContent=info.button;}};
  if(mode==='bulk'){sesatlasRunWithProgress(responsePromise.then(r=>r.ok),job=>{$('result').innerHTML=`${window.sesatlasJobBar(job)}<div class="empty">Konuşmacılar kaydediliyor; bu sekmeyi kapatmayın…</div>`},settleWork)}
  else await settleWork();
};
setMode('identify');loadStatus();loadSpeakers();loadDataSources();
</script>
</body>
</html>"""
