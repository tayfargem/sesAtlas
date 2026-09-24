# ruff: noqa: E501
"""Shared speaker-registration widget (Library "Kayıt" tab).

Self-contained HTML fragment + IIFE script embedded in ``ui/library.py``.
Every element id carries an ``en-`` prefix and the script exposes
``window.sesatlasEnrollment`` so it can coexist with the catalog script and
the page-level tab logic on the same page. The Sources page links into this
widget through ``/ui/workspace?tab=register&source=<id>``; the workspace page
calls :func:`preselectSource` for that deep link.
"""

ENROLLMENT_WIDGET_HTML = r"""<div class="modes en-modes" id="en-modes" role="tablist" aria-label="Kayıt türü">
  <button class="mode active" type="button" role="tab" id="en-mode-enroll" aria-controls="en-workFormPanel" aria-selected="true" tabindex="0" data-en-mode="enroll"><strong>Konuşmacı Kaydet</strong><span>Bir kişiyi referans sesleriyle sisteme ekler.</span></button>
  <button class="mode" type="button" role="tab" id="en-mode-bulk" aria-controls="en-workFormPanel" aria-selected="false" tabindex="-1" data-en-mode="bulk"><strong>Toplu Kayıt</strong><span>Klasör/CSV manifesti veya kayıtlı veri kaynağından çoklu ekleme.</span></button>
  <button class="mode" type="button" role="tab" id="en-mode-register" aria-controls="en-workFormPanel" aria-selected="false" tabindex="-1" data-en-mode="register"><strong>Çok Konuşmacılı Kayıt</strong><span>Tek ses kaydını diyarlaşıp her konuşmacıyı ayrı ayrı kaydeder.</span></button>
</div>
<section class="card quick-settings" id="en-quickSettings" hidden>
  <div class="card-head">
    <h2>Hızlı ayarlar</h2>
    <span class="hint">Sert kayıt filtresi tüm kayıt türlerinde geçerli bir uygulama ayarıdır; değişiklik yapılandırmaya kaydedilir ve çalışan uygulamaya hemen uygulanır. Süren bir kayıt veya benchmark işi varken ayar değiştirilemez.</span>
  </div>
  <div class="qs-body">
    <label class="qs-toggle" for="en-hardFilter">
      <input id="en-hardFilter" type="checkbox">
      <span>Sert kayıt filtreleme (kurallı kayıt)</span>
    </label>
    <p class="hint qs-help">Açıkken min. kayıt süresinin altındaki sesler atlanır ve kalan her sesin yalnız son bölümü analiz edilir; çağrı başındaki telesekreter/robot anonsları elenir. Daha önce farklı ayarlarla kaydedilen konuşmacılar yapılandırma uyumsuzluğu uyarısı alır.</p>
    <div class="qs-fields" id="en-hardFields" hidden>
      <div class="field">
        <label for="en-hardMin">Min. kayıt süresi (sn)</label>
        <input id="en-hardMin" type="number" min="1" step="1" value="120">
        <small>Bu sürenin altındaki kayıtlar atlanır (varsayılan 120).</small>
      </div>
      <div class="field">
        <label for="en-hardTail">Son bölüm (sn)</label>
        <input id="en-hardTail" type="number" min="1" step="1" value="60">
        <small>Her kaydın yalnız bu son bölümü analiz edilir (varsayılan 60).</small>
      </div>
    </div>
    <div id="en-quickStatus" class="hint" role="status" aria-live="polite"></div>
  </div>
</section>
<div class="workspace">
  <section class="card">
    <div class="card-head">
      <h2 id="en-formTitle">Konuşmacı kaydet</h2>
      <div id="en-formHint" class="hint">Tek veya birden fazla dosyada toplam 20 saniye–5 dakika gerçek konuşma sağlayın.</div>
    </div>
    <form id="en-workForm">
      <div id="en-identityFields" class="fields" hidden>
        <div class="field">
          <label for="en-speakerId">Konuşmacı kimliği</label>
          <input id="en-speakerId" type="text" autocomplete="off" list="en-speakerOptions" placeholder="Örn. person_001">
          <datalist id="en-speakerOptions"></datalist>
          <small id="en-speakerHelp">Kayıtlı kimliği yazarsanız o kişiye eklenir; yeni bir ad yazarsanız benzersiz kimlik otomatik üretilir.</small>
        </div>
        <div id="en-displayField" class="field" hidden>
          <label for="en-displayName">Görünen ad <span class="hint">(isteğe bağlı)</span></label>
          <input id="en-displayName" type="text" autocomplete="off" placeholder="Örn. Example Speaker">
          <small>Sonuçlarda okunabilir bir ad tutmak için.</small>
        </div>
      </div>
      <div id="en-bulkFields" class="fields" hidden>
        <div class="field">
          <label for="en-batchOrigin">Veri girişi</label>
          <select id="en-batchOrigin">
            <option value="upload">Bilgisayardan klasör/CSV</option>
            <option value="source">Kayıtlı veri kaynağı</option>
          </select>
          <small>Kayıtlı kaynak sunucudaki dosyaları yeniden yüklemeden kullanır.</small>
        </div>
        <div class="field">
          <label for="en-batchSource">Toplu kayıt biçimi</label>
          <select id="en-batchSource">
            <option value="directory">Kullanıcı klasörleri</option>
            <option value="manifest">CSV manifesti</option>
          </select>
          <small>Klasör adları kullanıcı kimliği olarak kullanılır.</small>
        </div>
        <div id="en-batchManifestField" class="field" hidden>
          <label for="en-batchManifest">CSV manifesti</label>
          <input id="en-batchManifest" class="picker" type="file" accept=".csv,text/csv">
          <small>speaker_id, path ve isteğe bağlı display_name sütunları.</small>
        </div>
        <div id="en-batchDataSourceField" class="field" hidden>
          <label for="en-batchDataSource">Veri kaynağı</label>
          <select id="en-batchDataSource"></select>
          <small>Veri Kaynakları ekranında etkin olan klasör kaynakları.</small>
        </div>
        <div id="en-batchSelectionField" class="field" hidden>
          <label for="en-batchSelection">Kişi seçimi</label>
          <select id="en-batchSelection">
            <option value="all">Tüm kişiler</option>
            <option value="count">İlk belirli sayıda kişi</option>
            <option value="selected">Listeden seç</option>
          </select>
          <small>Kaynak içeriğini kontrollü şekilde kaydedin.</small>
        </div>
        <div id="en-batchLimitField" class="field" hidden>
          <label for="en-batchLimit">Kişi sayısı</label>
          <input id="en-batchLimit" type="number" min="1" value="10">
          <small>Alfabetik sıradaki ilk kişi sayısı.</small>
        </div>
        <div id="en-batchSpeakersField" class="field" hidden>
          <label for="en-speakerFilter">Tespit edilen kişiler</label>
          <input id="en-speakerFilter" type="search" class="filter-input" placeholder="Ada veya kimliğe göre filtrele" autocomplete="off">
          <div class="picker-actions" id="en-speakerActions"><button type="button" id="en-speakerAll">Tümünü seç</button><button type="button" id="en-speakerNone">Seçimi kaldır</button><span id="en-inventoryCount" class="hint"></span></div>
          <div id="en-batchSpeakers" class="choices" aria-live="polite"></div>
          <small>Kaynak içeriğini kontrollü şekilde kaydedin; liste binlerce kişiyi barındırabilir.</small>
        </div>
        <div id="en-gsmField" class="field" hidden>
          <label for="en-gsmMode">Kayıt biçimi</label>
          <select id="en-gsmMode">
            <option value="roles">Rol bazlı (müşteri / çağrı merkezi)</option>
            <option value="split">Diyarlaşarak kaydet (544111_s1, ...)</option>
          </select>
          <div id="en-gsmInfo" class="hint"></div>
          <input id="en-gsmFilter" type="search" class="filter-input" placeholder="Telefon numarası ara" autocomplete="off">
          <div class="picker-actions"><button type="button" id="en-gsmAll">Tümünü seç</button><button type="button" id="en-gsmNone">Seçimi kaldır</button><span id="en-gsmCount" class="hint"></span></div>
          <div id="en-gsmList" class="choices"></div>
        </div>
      </div>
      <label id="en-drop" class="drop" for="en-audioFiles" role="button" tabindex="0" aria-label="Ses dosyalarını seçin veya buraya sürükleyin">
        <input id="en-audioFiles" type="file" accept="audio/*,.wav,.flac,.mp3,.ogg,.m4a" hidden>
        <span>
          <span class="upload-icon">↥</span>
          <strong id="en-dropTitle">Ses dosyalarını seçin veya buraya sürükleyin</strong>
          <p id="en-dropHelp">WAV veya FLAC önerilir · Toplam konuşma 20 saniye–5 dakika</p>
        </span>
      </label>
      <div id="en-folderPickerField" class="field" hidden>
        <label for="en-folderPicker">Ses ana klasörü</label>
        <input id="en-folderPicker" class="picker" type="file" accept="audio/*,.wav,.flac,.mp3,.ogg,.m4a" webkitdirectory directory multiple>
        <small>Klasördeki alt klasörler konuşmacı kimliği, dosyalar onun referansı olur.</small>
      </div>
      <div id="en-bulkPreview" class="bulk-preview" hidden></div>
      <div id="en-fileSummary" class="hint" hidden></div>
      <div id="en-fileList" class="file-list"></div>
      <div id="en-message" class="message" role="alert" tabindex="-1"></div>
      <span id="en-announce" class="sr-only" role="status" aria-live="polite"></span>
      <button id="en-submit" class="submit" type="submit">Konuşmacıyı Kaydet</button>
    </form>
  </section>
  <aside class="side">
    <section class="card result" aria-live="off">
      <h2>Sonuç</h2>
      <div id="en-result" tabindex="-1"><div class="empty">Kayıt sonucu burada görünecek.</div></div>
    </section>
    <section class="card speakers">
      <h2>Kayıtlı konuşmacılar</h2>
      <div id="en-speakerCount" class="hint">Yükleniyor…</div>
      <div id="en-speakerList" class="speaker-list"></div>
    </section>
  </aside>
</div>"""

ENROLLMENT_WIDGET_JS = r"""(()=>{
const modeInfo={
  enroll:{title:'Konuşmacı kaydet',hint:'Tek veya birden fazla dosyada toplam 20 saniye–5 dakika gerçek konuşma sağlayın.',button:'Konuşmacıyı Kaydet',multiple:true,needsId:true},
  register:{title:'Çok konuşmacılı kayıt',hint:'Tek bir ses kaydı diyarlaşır; her konuşmacı kayıt türevli kimliklerle kaydedilir.',button:'Konuşmacıları Kaydet',multiple:false,needsId:false},
  bulk:{title:'Toplu konuşmacı kaydı',hint:'Kullanıcı klasörlerini veya CSV manifestini seçin; kayıtlı veri kaynağı da kullanılabilir.',button:'Toplu Kaydı Başlat',multiple:true,needsId:false}
};
let mode='enroll',selectedFiles=[],speakers=[],dataSources=[],sourceInventory=[],gsmInventory=null,quickConfig=null,quickSaving=0,quickStatusTimer=0,skippedFiles=0,selectedSpeakerIds=new Set(),selectedPhones=new Set(),inventoryState='idle',loadedSourceId='';
// Client-side audio precheck: AudioContext-decoded durations keyed by a stable
// file identity, plus the verdict that keeps an upload from failing server-side.
const fileChecks=new Map();
let precheckToken=0,rejectedFiles=0;
const PRECHECK_MAX_FILES=24;
const checkKey=file=>`${file.name}|${file.size}|${file.lastModified}`;
const $=id=>document.getElementById(id);
const escapeHtml=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
async function parseResponse(response){const text=await response.text();let data=null;try{data=text?JSON.parse(text):null}catch{data=text}if(!response.ok){const detail=data&&typeof data.detail==='string'?data.detail:(data&&data.detail?JSON.stringify(data.detail):text||`HTTP ${response.status}`);throw new Error(detail)}return data}
function clearMessage(){const node=$('en-message');node.innerHTML='';node.className='message'}
function showMessage(text,bad=true){const node=$('en-message');node.textContent=text;node.className=bad?'message error':'message info'}
function escapeAttr(value){return escapeHtml(value)}
function setMode(value){
  mode=value;const info=modeInfo[mode];
  $('en-formTitle').textContent=info.title;$('en-formHint').textContent=info.hint;$('en-submit').textContent=info.button;
  document.querySelectorAll('#en-modes .mode').forEach(b=>b.classList.toggle('active',b.dataset.enMode===mode));
  const panel=document.getElementById('en-workFormPanel');
  if(panel)panel.setAttribute('aria-labelledby',`en-mode-${mode}`);
  $('en-identityFields').hidden=!info.needsId;
  $('en-displayField').hidden=!['enroll','register'].includes(mode);
  $('en-bulkFields').hidden=mode!=='bulk';
  $('en-audioFiles').multiple=info.multiple;selectedFiles=[];skippedFiles=0;rejectedFiles=0;fileChecks.clear();precheckToken++;$('en-audioFiles').value='';renderFiles();clearMessage();
  if(mode==='bulk'){$('en-audioFiles').setAttribute('webkitdirectory','');$('en-audioFiles').setAttribute('directory','')}
  else{$('en-audioFiles').removeAttribute('webkitdirectory');$('en-audioFiles').removeAttribute('directory')}
  $('en-dropTitle').textContent=mode==='bulk'?'Kullanıcı klasörlerini içeren ana klasörü seçin':(info.multiple?'Ses dosyalarını seçin veya buraya sürükleyin':'Ses dosyası seçin veya buraya sürükleyin');
  $('en-dropHelp').textContent=mode==='bulk'?'Ana klasörün altında bir klasör = bir kullanıcı':(mode==='enroll'?'Dosya sayısı serbest · Toplam konuşma 20 saniye–5 dakika':'WAV veya FLAC önerilir');
  updateBulkControls();
  quickVisible();
}
function updateBulkControls(){
  const registered=mode==='bulk'&&$('en-batchOrigin').value==='source';
  const manifest=$('en-batchSource').value==='manifest';
  const gsm=!!gsmInventory;
  const sourceId=$('en-batchDataSource').value;
  const selectable=$('en-batchSelection').value==='selected';
  $('en-batchSource').parentElement.hidden=registered;
  $('en-batchManifestField').hidden=mode!=='bulk'||registered||!manifest;
  $('en-batchDataSourceField').hidden=!registered;
  $('en-batchSelectionField').hidden=!registered||gsm;
  $('en-batchLimitField').hidden=!registered||gsm||$('en-batchSelection').value!=='count';
  // The inventory is shown whenever a source is actually being scanned, resolved
  // or failed — not only in the explicit "Listeden seç" mode — so the selected
  // source's content is always visible instead of a silent zero count.
  $('en-batchSpeakersField').hidden=!registered||gsm||!selectable&&inventoryState==='idle';
  $('en-speakerActions').hidden=!selectable;
  $('en-gsmField').hidden=!registered||!gsm;
  $('en-drop').hidden=mode==='bulk'||registered;
  $('en-folderPickerField').hidden=mode!=='bulk'||registered;
  if(registered)$('en-formHint').textContent='Seçili veri kaynağındaki mevcut içerik yeniden yüklenmeden kataloğa kaydedilir.';
  if(registered){
    // The data-source select is pre-populated, so waiting for a change event
    // would leave the summary at "0 konuşmacı" even though the folder is full.
    if(sourceId&&sourceId!==loadedSourceId&&inventoryState!=='loading')loadBatchInventory();
  }else if(loadedSourceId){
    loadedSourceId='';sourceInventory=[];gsmInventory=null;selectedSpeakerIds=new Set();selectedPhones=new Set();inventoryState='idle';
  }
  $('en-submit').disabled=mode==='bulk'&&registered&&bulkPending();
  renderBulkPreview();
}
function bulkPending(){
  if(mode!=='bulk'||$('en-batchOrigin').value!=='source'||gsmInventory)return false;
  return inventoryState==='loading'||(inventoryState==='idle'&&!!$('en-batchDataSource').value);
}
function bulkPlan(){
  if(mode!=='bulk')return null;
  if($('en-batchOrigin').value!=='source'){
    const folders=speakerFolders();
    const totalBytes=selectedFiles.reduce((sum,file)=>sum+(file.size||0),0);
    return{speakers:folders.length,files:selectedFiles.length,bytes:totalBytes,ids:folders,scope:'Yüklenen klasörler'};
  }
  if(gsmInventory){
    const phones=[...selectedPhones];
    return{speakers:phones.length,files:gsmInventory.phones.filter(p=>phones.includes(p.phone)).reduce((sum,p)=>sum+p.validCount,0),ids:phones,scope:'GSM telefonları'};
  }
  if(bulkPending())return{speakers:0,files:0,ids:[],scope:'Envanter taranıyor…',pending:true};
  if(inventoryState==='error')return null;
  const selection=$('en-batchSelection').value;
  const limit=Number($('en-batchLimit').value)||10;
  if(selection==='count'){
    const ids=sourceInventory.slice(0,limit).map(item=>item.speakerId);
    return{speakers:ids.length,files:sourceInventory.slice(0,limit).reduce((sum,item)=>sum+(item.fileCount??0),0),ids,scope:'Alfabetik ilk N'};
  }
  if(selection==='selected'){
    const chosen=sourceInventory.filter(item=>selectedSpeakerIds.has(item.speakerId));
    return{speakers:chosen.length,files:chosen.reduce((sum,item)=>sum+(item.fileCount??0),0),ids:chosen.map(item=>item.speakerId),scope:'Seçili kişiler'};
  }
  return{speakers:sourceInventory.length,files:sourceInventory.reduce((sum,item)=>sum+(item.fileCount??0),0),ids:sourceInventory.map(item=>item.speakerId),scope:'Tüm kişiler'};
}
function renderBulkPreview(){
  const box=$('en-bulkPreview');
  if(!box)return;
  const plan=bulkPlan();
  if(!plan){box.hidden=true;box.innerHTML='';return}
  const ids=plan.ids.slice(0,8);
  const list=ids.length?`<div class="bulk-preview-ids">${ids.map(escapeHtml).map(id=>`<span class="chip">${id}</span>`).join('')}${plan.ids.length>ids.length?`<span class="chip muted">+${plan.ids.length-ids.length}</span>`:''}</div>`:'';
  const size=plan.bytes?` · ${(plan.bytes/1024/1024).toFixed(1)} MB`:'';
  box.hidden=false;
  box.innerHTML=plan.pending?'<span class="muted">Envanter taranıyor; özet hazırlanıyor…</span>':`<b>${plan.speakers} konuşmacı · ${plan.files} dosya${size}</b> <span class="muted">${escapeHtml(plan.scope)}</span>${list}`;
}
function confirmBulk(plan){
  if(!plan||plan.pending)return true;
  if(!plan.speakers)return false;
  const ids=plan.ids.slice(0,5);
  const more=plan.ids.length>ids.length?` (+${plan.ids.length-ids.length} kişi)`:'';
  return confirm(`${plan.scope}\n\n${plan.speakers} konuşmacı · ${plan.files} dosya kaydedilecek.\n${ids.join(', ')}${more}\n\nBaşlatılsın mı?`);
}
function speakerLabel(item){return item.displayName?`${item.displayName} · ${item.speakerId}`:item.speakerId}
function relativePathOf(file){return (file.webkitRelativePath||file.name).replaceAll('\\','/')}
function speakerFolders(){
  const folders=new Set();
  selectedFiles.forEach(file=>{const parts=relativePathOf(file).split('/').filter(Boolean);if(parts.length>2)folders.add(parts[1])});
  return [...folders];
}
function precheckLimits(){
  const audio=(quickConfig&&quickConfig.audio)||{};
  return {min:Number(audio.min_file_duration_seconds)||0,max:Number(audio.max_duration_seconds)||0,truncate:(audio.over_duration_policy||'reject')==='truncate'};
}
function applyPrecheckVerdicts(){
  const {min,max,truncate}=precheckLimits();
  const keep=[],rejected=[];
  selectedFiles.forEach(file=>{
    const check=fileChecks.get(checkKey(file));
    if(!check||!check.verdict){keep.push(file);return}
    if(check.verdict==='short'||(check.verdict==='long'&&!truncate))rejected.push({file,check});else keep.push(file);
  });
  rejectedFiles=rejected.length;
  if(rejected.length)selectedFiles=keep;
  return rejected;
}
async function precheckFiles(){
  const token=++precheckToken;
  const limits=precheckLimits();
  const pending=selectedFiles.filter(file=>!fileChecks.has(checkKey(file))).slice(0,PRECHECK_MAX_FILES);
  if(!pending.length)return;
  const AudioCtor=window.AudioContext||window.webkitAudioContext;
  let ctx=null;
  if(AudioCtor){try{ctx=new AudioCtor()}catch{ctx=null}}
  for(const file of pending){
    let duration=null;
    if(ctx){try{duration=(await ctx.decodeAudioData(await file.arrayBuffer())).duration}catch{duration=null}}
    if(token!==precheckToken)return;
    const check={duration,verdict:'',note:''};
    if(duration!=null){
      if(limits.min>0&&duration<limits.min){check.verdict='short';check.note=`${duration.toFixed(1)} sn · min ${limits.min} sn altında`}
      else if(limits.max>0&&duration>limits.max){
        check.verdict=limits.truncate?'truncate':'long';
        check.note=limits.truncate?`${duration.toFixed(1)} sn · max ${limits.max} sn, baştan kesilecek`:`${duration.toFixed(1)} sn · max ${limits.max} sn üstü`;
      }else check.note=`${duration.toFixed(1)} sn`;
    }
    fileChecks.set(checkKey(file),check);
  }
  if(ctx){try{await ctx.close()}catch{}}
  if(token!==precheckToken)return;
  const rejected=applyPrecheckVerdicts();
  renderFiles();
  if(rejected.length)showMessage(`${rejected.length} dosya süre sınırı nedeniyle çıkarıldı: ${rejected.slice(0,3).map(item=>item.file.name).join(', ')}${rejected.length>3?' …':''}`);
}
function renderFiles(){
  const box=$('en-fileList'),summary=$('en-fileSummary');
  const totalBytes=selectedFiles.reduce((sum,file)=>sum+(file.size||0),0);
  const notes=[];
  if(selectedFiles.length)notes.push(`${selectedFiles.length} dosya · ${(totalBytes/1024/1024).toFixed(1)} MB`);
  const folders=mode==='bulk'?speakerFolders():[];
  if(folders.length)notes.push(`${folders.length} konuşmacı klasörü`);
  if(skippedFiles)notes.push(`${skippedFiles} desteklenmeyen dosya atlandı`);
  if(rejectedFiles)notes.push(`${rejectedFiles} dosya süre sınırı nedeniyle elendi`);
  if(mode==='bulk'&&$('en-batchSource').value==='directory'){
    const unattributed=selectedFiles.filter(file=>relativePathOf(file).split('/').filter(Boolean).length<3).length;
    if(unattributed)notes.push(`${unattributed} dosya ana klasör kökünde (konuşmacı klasörü yok); kaydedilmeyecek`);
  }
  summary.hidden=!notes.length;summary.textContent=notes.join(' · ');
  if(!selectedFiles.length){box.innerHTML='';return}
  box.innerHTML=selectedFiles.slice(0,120).map((file,index)=>{
    const rel=relativePathOf(file);
    const path=rel.includes('/')?rel:null;
    const check=fileChecks.get(checkKey(file));
    const note=check&&check.note?`<em class="file-dur${check.verdict?' warn':''}">${escapeHtml(check.note)}</em>`:'';
    return `<div class="file"><span class="file-name"><strong>${escapeHtml(file.name)}</strong>${path?`<em>${escapeHtml(path)}</em>`:''}${note}</span><span class="file-size">${(file.size/1024/1024).toFixed(1)} MB</span><button type="button" class="iconbtn" data-remove-file="${index}" title="Dosyayı listeden çıkar">✕</button></div>`;
  }).join('')+(selectedFiles.length>120?`<div class="file">… ve ${selectedFiles.length-120} dosya daha</div>`:'');
}
function addFiles(list){
  const incoming=[...list];
  const files=incoming.filter(file=>file&&(file.name.endsWith('.wav')||file.name.endsWith('.flac')||file.name.endsWith('.mp3')||file.name.endsWith('.ogg')||file.name.endsWith('.m4a')||file.type.startsWith('audio')));
  skippedFiles+=Math.max(0,incoming.length-files.length);
  if(files.length)selectedFiles=modeInfo[mode].multiple?selectedFiles.concat(files):files.slice(0,1);
  renderFiles();clearMessage();
  precheckFiles();
}
async function loadSpeakers(){
  try{
    const data=await parseResponse(await fetch('/v1/speakers?status=active'));
    speakers=Array.isArray(data)?data:(data&&(data.speakers||data.items))||[];
    $('en-speakerCount').textContent=`${speakers.length} aktif konuşmacı`;
    $('en-speakerList').innerHTML=(speakers.length?speakers.slice(0,60).map(s=>`<div class="speaker-chip"><strong>${escapeHtml(s.displayName||s.externalId)}</strong><span>${escapeHtml(s.externalId)}</span></div>`).join(''):'<div class="empty">Henüz kayıtlı konuşmacı yok.</div>')+(speakers.length>60?`<div class="empty">… ve ${speakers.length-60} kişi daha</div>`:'')+(speakers.length?' <a href="/ui/workspace?tab=catalog" style="color:var(--accent);font-weight:700;text-decoration:none">Katalog →</a>':'');
    $('en-speakerOptions').innerHTML=speakers.map(s=>`<option value="${escapeAttr(s.externalId)}">${escapeHtml(s.displayName||'')}</option>`).join('');
  }catch(error){$('en-speakerCount').textContent=`Konuşmacılar alınamadı: ${error.message}`}
}
async function loadDataSources(){
  try{
    const data=await parseResponse(await fetch('/v1/data-sources'));
    dataSources=Array.isArray(data)?data:(data&&(data.sources||data.items))||[];
    $('en-batchDataSource').innerHTML=dataSources.filter(s=>s.sourceType==='folder').map(s=>`<option value="${escapeAttr(s.id)}">${escapeHtml(s.name)}</option>`).join('')||'<option value="">Etkin klasör kaynağı yok</option>';
  }catch(error){showMessage(`Veri kaynakları alınamadı: ${error.message}`)}
}
function renderGsmChoices(){
  if(!gsmInventory)return;
  const term=$('en-gsmFilter').value.trim().toLowerCase();
  const phones=gsmInventory.phones.filter(phone=>!term||phone.phone.toLowerCase().includes(term));
  $('en-gsmList').innerHTML=phones.length?phones.map(phone=>{const skipped=phone.fileCount-phone.validCount;const dirs=[phone.gelenCount?`gelen: ${phone.gelenCount}`:'',phone.gidenCount?`giden: ${phone.gidenCount}`:''].filter(Boolean).join(' · ');return `<label class="pick"><input type="checkbox" class="en-ephone" value="${escapeAttr(phone.phone)}"${selectedPhones.has(phone.phone)&&phone.validCount?' checked':''}${phone.validCount?'':' disabled'}> <b>${escapeHtml(phone.phone)}</b><span class="muted">${phone.validCount}/${phone.fileCount} kayıt${dirs?` · ${dirs}`:''}</span>${skipped?`<span class="chip">⚠ ${skipped} atlandı</span>`:''}${phone.validCount?'':'<span class="chip">kayıt yapılamaz</span>'}</label>`}).join(''):'<div class="empty">Eşleşen telefon numarası yok.</div>';
  const selectable=gsmInventory.phones.filter(phone=>phone.validCount);
  $('en-gsmCount').textContent=`Seçili ${selectable.filter(phone=>selectedPhones.has(phone.phone)).length}/${selectable.length} telefon${term?` · ${phones.length} eşleşme`:''}`;
  const totalValid=gsmInventory.phones.reduce((sum,item)=>sum+item.validCount,0);
  const warnings=gsmInventory.warnings||[];
  $('en-gsmInfo').textContent=`${gsmInventory.phones.length} telefon · ${totalValid} geçerli kayıt${warnings.length?` · ⚠ ${warnings.length} uyarı (ilk: ${warnings[0]})`:''}`;
}
function renderSpeakerChoices(){
  if(inventoryState==='loading'){$('en-batchSpeakers').innerHTML='<div class="empty">Envanter taranıyor…</div>';$('en-inventoryCount').textContent='';return}
  if(inventoryState==='error'){$('en-batchSpeakers').innerHTML='<div class="empty">Envanter alınamadı. <button type="button" id="en-retryInventory">Yeniden dene</button></div>';$('en-inventoryCount').textContent='';return}
  const term=$('en-speakerFilter').value.trim().toLowerCase();
  const items=sourceInventory.filter(item=>!term||`${item.speakerId} ${item.displayName||''}`.toLowerCase().includes(term));
  const shown=items.slice(0,300);
  // Outside "Listeden seç" the inventory is a read-only overview: checkboxes
  // would imply a selection that the plan ignores.
  const selectable=$('en-batchSelection').value==='selected';
  const row=item=>{
    const body=`<b>${escapeHtml(item.displayName||item.speakerId)}</b><span class="muted">${escapeHtml(item.speakerId)} · ${item.fileCount??item.profileCount??0} dosya</span>`;
    return selectable?`<label class="pick"><input type="checkbox" class="en-speaker-choice" value="${escapeAttr(item.speakerId)}"${selectedSpeakerIds.has(item.speakerId)?' checked':''}> ${body}</label>`:`<div class="pick">${body}</div>`;
  };
  $('en-batchSpeakers').innerHTML=shown.length?shown.map(row).join('')+(items.length>shown.length?`<div class="empty">… ve ${items.length-shown.length} kişi daha (arama ile daraltın)</div>`:''):'<div class="empty">Eşleşen kişi yok.</div>';
  $('en-inventoryCount').textContent=`Seçili ${selectedSpeakerIds.size}/${sourceInventory.length} kişi${term?` · ${items.length} eşleşme`:''}`;
}
function setInventoryState(next){inventoryState=next;renderSpeakerChoices();updateBulkControls();renderBulkPreview()}
async function loadBatchInventory(){
  const id=$('en-batchDataSource').value;
  // Marked before the await so the re-entrant updateBulkControls() call from
  // setInventoryState() does not start a second identical request.
  loadedSourceId=id;
  sourceInventory=[];gsmInventory=null;selectedSpeakerIds=new Set();selectedPhones=new Set();
  $('en-speakerFilter').value='';$('en-gsmFilter').value='';
  $('en-gsmList').innerHTML='';$('en-gsmInfo').textContent='';$('en-gsmCount').textContent='';
  if(!id){setInventoryState('idle');return}
  setInventoryState('loading');
  try{
    const data=await parseResponse(await fetch(`/v1/data-sources/${encodeURIComponent(id)}/inventory`));
    if((data.folderLayout||'')==='gsm'){
      gsmInventory={phones:data.phones||[],warnings:data.warnings||[]};
      gsmInventory.phones.forEach(phone=>{if(phone.validCount)selectedPhones.add(phone.phone)});
      setInventoryState('ready');
      renderGsmChoices();
    }else{
      sourceInventory=data.items||[];
      setInventoryState('ready');
      renderSpeakerChoices();
    }
  }catch(error){setInventoryState('error');showMessage(`Envanter alınamadı: ${error.message}`)}
}
function stateBadge(state){
  const label=state==='pending'?'İşleniyor':state==='done'?'Tamamlandı':state==='failed'?'Başarısız':state;
  const kind=state==='done'?'good':state==='failed'?'bad':state==='pending'?'warn':'';
  return `<span class="result-state ${kind}">${escapeHtml(label)}</span>`;
}
function technical(payload){
  if(!payload||typeof payload!=='object')return '';
  const rows=[];
  if(payload.modelKey)rows.push(['Model',payload.modelKey]);
  if(payload.latencyMs!=null)rows.push(['Gecikme',`${payload.latencyMs} ms`]);
  if(payload.configFingerprint)rows.push(['Yapılandırma',payload.configFingerprint]);
  if(payload.technical)rows.push(['Ayrıntı',payload.technical]);
  if(!rows.length)return '';
  return `<details class="tech"><summary>Teknik ayrıntı</summary><pre>${escapeHtml(rows.map(([k,v])=>`${k}: ${v}`).join('\n'))}</pre></details>`;
}
function renderResult(data){
  if(typeof data==='string'){$('en-result').innerHTML=`<div class="empty">${escapeHtml(data)}</div>`;return}
  if(Array.isArray(data)){$('en-result').innerHTML=data.length?data.map(item=>`<div class="metric"><span>${escapeHtml(item.modelKey||item.model||'')}</span><strong>${escapeHtml(item.text??item.result??'')}</strong></div>`).join(''):'<div class="empty">Sonuç yok.</div>';return}
  const speakerIds=data.speakerIds||data.speakers||[];
  const speakerList=Array.isArray(speakerIds)?speakerIds:[speakerIds];
  const rows=[];
  if(data.status)rows.push(['Durum',data.status]);
  if(data.message)rows.push(['Mesaj',data.message]);
  if(data.speakerId)rows.push(['Kimlik',data.speakerId]);
  if(data.displayName)rows.push(['Görünen ad',data.displayName]);
  if(data.count!=null)rows.push(['Konuşmacı',data.count]);
  if(data.referenceCount!=null)rows.push(['Referans',data.referenceCount]);
  if(data.total!=null)rows.push(['Toplam',data.total]);
  $('en-result').innerHTML=`<div class="result-state">${data.status?stateBadge(data.status):''}${data.jobId?`<span class="hint">${escapeHtml(data.jobId)}</span>`:''}</div>`+(speakerList.filter(Boolean).length?`<div class="metric"><span>Konuşmacılar</span><strong>${speakerList.map(id=>escapeHtml(id)).join(', ')}</strong></div>`:'')+rows.map(([k,v])=>`<div class="metric"><span>${escapeHtml(k)}</span><strong>${escapeHtml(v)}</strong></div>`).join('')+technical(data);
}
function announce(text){const node=$('en-announce');if(node)node.textContent=text}
async function settleWork(responsePromise){
  try{
    const data=await parseResponse(await responsePromise);
    renderResult(data);
    await loadSpeakers();
    if(window.sesatlasWorkspace&&typeof window.sesatlasWorkspace.refreshCatalog==='function')window.sesatlasWorkspace.refreshCatalog();
    clearMessage();
    const count=Array.isArray(data&&(data.speakerIds||data.speakers))?(data.speakerIds||data.speakers).length:(data&&(data.count||data.total))||0;
    announce(count?`Kayıt tamamlandı. ${count} konuşmacı işlendi.`:'Kayıt tamamlandı.');
    $('en-result').focus();
  }catch(error){
    const message=friendlyError(error);
    showMessage(message);
    $('en-result').innerHTML=`<div class="empty">İşlem tamamlanamadı.<br>${escapeHtml(message)}</div>`;
    announce(`İşlem tamamlanamadı. ${message}`);
    $('en-message').focus();
  }finally{
    $('en-submit').disabled=false;$('en-submit').textContent=modeInfo[mode].button;
  }
}
function buildRegisteredBulkPayload(){
  if(gsmInventory)return {selection:'selected',speakerIds:[...selectedPhones],gsmMode:$('en-gsmMode').value};
  const selection=$('en-batchSelection').value;
  return {selection,limit:Number($('en-batchLimit').value)||10,speakerIds:[...selectedSpeakerIds]};
}
function quickStatus(text,sticky=false){const node=$('en-quickStatus');if(!node)return;node.textContent=text;if(quickStatusTimer)clearTimeout(quickStatusTimer);if(text&&!sticky)quickStatusTimer=setTimeout(()=>{node.textContent=''},5000)}
function quickVisible(){
  const panel=$('en-quickSettings');
  if(panel)panel.hidden=!['enroll','bulk'].includes(mode);
}
function quickEnrollment(){return (quickConfig&&quickConfig.enrollment)||{}}
function applyQuickValues(){const en=quickEnrollment();$('en-hardFilter').checked=Boolean(en.hard_filtering);$('en-hardMin').value=en.hard_filter_min_seconds??120;$('en-hardTail').value=en.hard_filter_tail_seconds??60;syncQuickFields()}
function setQuickLocked(locked){$('en-hardFilter').disabled=locked;if(locked){$('en-hardMin').disabled=true;$('en-hardTail').disabled=true}else syncQuickFields()}
function syncQuickFields(){
  const on=$('en-hardFilter').checked&&!$('en-hardFilter').disabled;
  $('en-hardFields').hidden=!on;
  $('en-hardMin').disabled=!on;
  $('en-hardTail').disabled=!on;
}
function friendlyError(error){
  const text=String((error&&error.message)||error||'');
  if(text==='Job was stopped')return 'Kayıt durduruldu; tamamlanan konuşmacılar kataloğa kaydedildi.';
  if(/already running/i.test(text))return 'Sistemde başka bir ağır iş sürüyor; lütfen onun bitmesini bekleyin.';
  if(/^No active job/i.test(text))return 'Çalışan bir iş yok.';
  return text;
}
async function loadQuickSettings(){
  try{
    const data=await parseResponse(await fetch('/v1/config'));
    quickConfig=(data&&data.config)||null;
    if(!quickConfig)throw new Error('yapılandırma yanıtı boş');
    applyQuickValues();
    setQuickLocked(false);
    // Limits are only known once the config arrives; classify what is staged.
    if(selectedFiles.length)precheckFiles();
  }catch(error){setQuickLocked(true);quickStatus(`Ayarlar alınamadı (${error.message}); kayıt filtresi değiştirilemiyor.`,true)}
}
async function saveQuickSettings(){
  if(quickSaving)return;
  if(!quickConfig){quickStatus('Ayarlar yüklenemediği için kayıt filtresi değiştirilemiyor.',true);return}
  const min=Number($('en-hardMin').value)||0;
  const tail=Number($('en-hardTail').value)||0;
  if(min<tail){applyQuickValues();quickStatus('Min. kayıt süresi son bölümden küçük olamaz; kayıtlı değerler geri yüklendi.',true);return}
  let busy=false;
  try{const job=await parseResponse(await fetch('/v1/jobs/active'));busy=Boolean(job&&job.active)}catch{}
  if(busy){applyQuickValues();quickStatus('Sistemde bir kayıt veya benchmark işi sürüyor; ayar değişikliği için işin bitmesini bekleyin.',true);return}
  const payload=JSON.parse(JSON.stringify(quickConfig));
  if(!payload.enrollment)payload.enrollment={};
  payload.enrollment.hard_filtering=$('en-hardFilter').checked;
  payload.enrollment.hard_filter_min_seconds=min;
  payload.enrollment.hard_filter_tail_seconds=tail;
  quickSaving=1;setQuickLocked(true);quickStatus('Yapılandırma uygulanıyor…');
  try{
    const data=await parseResponse(await fetch('/v1/config/save',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)}));
    quickConfig=(data&&data.config)||quickConfig;
    applyQuickValues();
    quickStatus(data&&data.status==='SAVED_AND_APPLIED'?'Yapılandırma kaydedildi ve uygulandı.':'Yapılandırma güncellendi.');
  }catch(error){applyQuickValues();quickStatus(`Kaydedilemedi (${error.message}); kayıtlı değerler geri yüklendi.`,true)}
  finally{quickSaving=0;setQuickLocked(false)}
}
function jobProgress(job){
  const hint=job.phase==='upload'?'Dosyalar sunucuya yükleniyor…':'Konuşmacılar kaydediliyor; bu sekmeyi kapatmayın…';
  return `${window.sesatlasJobBar?window.sesatlasJobBar(job):''}<div class="empty">${hint}<br>Duraklat/Devam/Durdur kontrolleri sayfa başındaki iş şeridindedir.</div>`;
}
$('en-workForm').addEventListener('submit',async event=>{
  event.preventDefault();clearMessage();
  const info=modeInfo[mode];
  const speakerId=$('en-speakerId').value.trim();
  const registeredBulk=mode==='bulk'&&$('en-batchOrigin').value==='source';
  if(!registeredBulk&&!selectedFiles.length){showMessage(mode==='bulk'?'Lütfen ses ana klasörünü seçin.':'Lütfen önce bir ses dosyası seçin.');return}
  if(info.needsId&&!speakerId){showMessage('Lütfen konuşmacı kimliğini girin.');return}
  if(mode==='bulk'&&!registeredBulk&&$('en-batchSource').value==='manifest'&&!$('en-batchManifest').files.length){showMessage('Lütfen CSV manifestini seçin.');return}
  if(registeredBulk&&!$('en-batchDataSource').value){showMessage('Lütfen bir veri kaynağı seçin.');return}
  if(registeredBulk&&bulkPending()){showMessage('Envanter taranıyor; lütfen bir saniye bekleyin.');return}
  if(registeredBulk&&inventoryState==='error'){showMessage('Envanter alınamadı; listeyi yeniden deneyin.');return}
  if(registeredBulk&&gsmInventory&&!selectedPhones.size){showMessage('Lütfen en az bir telefon numarası seçin.');return}
  if(registeredBulk&&!gsmInventory&&$('en-batchSelection').value==='selected'&&!selectedSpeakerIds.size){showMessage('Listeden seç modunda en az bir kişi seçin.');return}
  if(mode==='bulk'&&!confirmBulk(bulkPlan())){showMessage('Toplu kayıt başlatılmadı.');return}
  const form=new FormData();let endpoint=null;let responsePromise=null;
  if(mode==='enroll'){
    endpoint='/v1/enrollment';
    const knownId=speakers.some(s=>s.externalId===speakerId);
    form.append('speaker_id',speakerId);
    if(!knownId)form.append('mode','newPerson');
    if($('en-displayField').hidden!==true&&$('en-displayName').value.trim())form.append('display_name',$('en-displayName').value.trim());
    selectedFiles.forEach(file=>form.append('audio_files',file));
    responsePromise=fetch(endpoint,{method:'POST',body:form});
  }else if(mode==='register'){
    endpoint='/v1/enrollment/recording';
    if($('en-displayName').value.trim())form.append('display_name',$('en-displayName').value.trim());
    form.append('audio_file',selectedFiles[0]);
    responsePromise=fetch(endpoint,{method:'POST',body:form});
  }else if(registeredBulk){
    const id=$('en-batchDataSource').value;
    const payload=buildRegisteredBulkPayload();
    responsePromise=fetch(`/v1/data-sources/${encodeURIComponent(id)}/enroll`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
  }else{
    endpoint='/v1/enrollment/batch';
    form.append('source_type',$('en-batchSource').value);
    if($('en-batchSource').value==='manifest')form.append('manifest_file',$('en-batchManifest').files[0]);
    if($('en-batchSource').value==='directory'){
      // Klasör kökündeki dosyaların konuşmacı klasörü yoktur; arka uç yalnız
      // alt klasörleri konuşmacı saydığından bunları atlayıp kullanıcıya bildir.
      let unattributed=0;
      selectedFiles.forEach(file=>{
        const parts=(file.webkitRelativePath||file.name).replaceAll('\\','/').split('/').filter(Boolean);
        if(parts.length<3){unattributed++;return}
        form.append('audio_files',file,file.name);
        form.append('relative_paths',parts.slice(1).join('/'));
      });
      if(unattributed){
        if(selectedFiles.length>unattributed){showMessage(`${unattributed} dosya ana klasör kökünde (konuşmacı klasörü yok) olduğu için atlandı; ${selectedFiles.length-unattributed} dosya ile kayıt sürüyor.`);}
        else{showMessage('Seçilen dosyaların tümü ana klasör kökünde; en az bir konuşmacı klasörü içeren dosya seçin.');return}
      }
    }else{
      selectedFiles.forEach(file=>{
        const parts=(file.webkitRelativePath||file.name).replaceAll('\\','/').split('/').filter(Boolean);
        form.append('audio_files',file,file.name);
        form.append('relative_paths',parts.length>1?parts.slice(1).join('/'):parts[0]);
      });
    }
    responsePromise=fetch(endpoint,{method:'POST',body:form});
  }
  $('en-submit').disabled=true;$('en-submit').textContent='İşleniyor…';
  if(mode==='bulk'&&window.sesatlasRunWithProgress){
    window.sesatlasRunWithProgress(
      responsePromise.then(response=>response.ok),
      job=>{$('en-result').innerHTML=jobProgress(job)},
      ()=>settleWork(responsePromise)
    );
  }else{
    await settleWork(responsePromise);
  }
});
window.sesatlasTabs($('en-modes'),tab=>setMode(tab.dataset.enMode));
window.sesatlasDropKeys($('en-drop'),()=>$('en-audioFiles').click());
$('en-audioFiles').addEventListener('change',event=>addFiles(event.target.files));
$('en-folderPicker').addEventListener('change',event=>addFiles(event.target.files));
$('en-fileList').addEventListener('click',event=>{const button=event.target.closest('[data-remove-file]');if(!button)return;const file=selectedFiles[Number(button.dataset.removeFile)];if(file)fileChecks.delete(checkKey(file));selectedFiles.splice(Number(button.dataset.removeFile),1);renderFiles()});
['dragover','drop'].forEach(type=>$('en-drop').addEventListener(type,event=>{event.preventDefault();if(type==='drop')addFiles(event.dataTransfer.files)}));
$('en-batchOrigin').addEventListener('change',updateBulkControls);
$('en-batchSource').addEventListener('change',updateBulkControls);
$('en-batchSelection').addEventListener('change',()=>{updateBulkControls();renderSpeakerChoices()});
$('en-batchDataSource').addEventListener('change',loadBatchInventory);
$('en-batchLimit').addEventListener('input',renderBulkPreview);
$('en-speakerFilter').addEventListener('input',renderSpeakerChoices);
$('en-speakerAll').addEventListener('click',()=>{renderSpeakerChoices();const term=$('en-speakerFilter').value.trim().toLowerCase();sourceInventory.filter(item=>!term||`${item.speakerId} ${item.displayName||''}`.toLowerCase().includes(term)).forEach(item=>selectedSpeakerIds.add(item.speakerId));renderSpeakerChoices();renderBulkPreview()});
$('en-speakerNone').addEventListener('click',()=>{selectedSpeakerIds.clear();renderSpeakerChoices();renderBulkPreview()});
$('en-batchSpeakers').addEventListener('change',event=>{const box=event.target.closest('.en-speaker-choice');if(!box)return;if(box.checked)selectedSpeakerIds.add(box.value);else selectedSpeakerIds.delete(box.value);$('en-inventoryCount').textContent=`Seçili ${selectedSpeakerIds.size}/${sourceInventory.length} kişi`;renderBulkPreview()});
$('en-batchSpeakers').addEventListener('click',event=>{if(event.target.id==='en-retryInventory')loadBatchInventory()});
$('en-gsmFilter').addEventListener('input',renderGsmChoices);
$('en-gsmAll').addEventListener('click',()=>{if(!gsmInventory)return;gsmInventory.phones.forEach(phone=>{if(phone.validCount)selectedPhones.add(phone.phone)});renderGsmChoices();renderBulkPreview()});
$('en-gsmNone').addEventListener('click',()=>{selectedPhones.clear();renderGsmChoices();renderBulkPreview()});
$('en-gsmList').addEventListener('change',event=>{const box=event.target.closest('.en-ephone');if(!box)return;if(box.checked)selectedPhones.add(box.value);else selectedPhones.delete(box.value);renderGsmChoices();renderBulkPreview()});
$('en-hardFilter').addEventListener('change',()=>{syncQuickFields();saveQuickSettings()});
$('en-hardMin').addEventListener('change',saveQuickSettings);
$('en-hardTail').addEventListener('change',saveQuickSettings);
async function preselectSource(id){
  setMode('bulk');
  $('en-batchOrigin').value='source';
  if(!dataSources.length)await loadDataSources();
  const select=$('en-batchDataSource');
  const known=[...select.options].some(option=>option.value===id);
  if(known)select.value=id;
  else showMessage(`"${id}" veri kaynağı bulunamadı veya etkin değil; listeden bir kaynak seçin.`);
  updateBulkControls();
  // updateBulkControls() already starts the inventory request for the selected
  // source; only step in when it could not (e.g. the id was not known).
  if($('en-batchDataSource').value!==loadedSourceId)await loadBatchInventory();
}
window.sesatlasEnrollment={preselectSource};
setMode('enroll');loadSpeakers();loadDataSources();loadQuickSettings();
})();"""
