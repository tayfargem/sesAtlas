# ruff: noqa: E501
"""Analysis tools panel: identify, verify, multi-speaker, emotion and transcription.

Source-first flow: the user picks the sound input (a single record file, a batch
of record files/folders, an attached data source or the retained reference
recordings of the enrolled library) and only then the operation to apply. Batch
sources run every operation per file and show the results as a table with
expandable details plus a CSV export. Registration lives in the workspace
``register`` tab (``ui/enrollment.py``), catalog and coherence in the workspace
``catalog``/``coherence`` tabs (``ui/library.py``).
"""

# Analysis panel content for the workspace "Analiz" tab. The surrounding page
# (``ui/workspace.py``) owns the shell, intro, ``#ready`` indicator and the
# "Konuşmacı kaydet" action; this fragment carries only the two tool sections
# and the batch-results section.
TOOLS_MAIN_HTML = r"""<div class="ws-head">
  <h2>Analiz araçları</h2>
  <p class="lead">Önce ses kaynağını, sonra uygulanacak işlemi seçin. Konuşmacı kaydı, katalog yönetimi ve bütünlük denetimi çalışma alanındadır. Toplu kaynaklarda sonuçlar dosya başına tabloda gösterilir ve CSV olarak dışa aktarılabilir.</p>
</div>
<section class="card tool-section" aria-labelledby="sourceTitle">
  <div class="card-head"><h2 id="sourceTitle">1 · Ses kaynağı</h2><p class="hint">Analiz edilecek sesi nereden seçeceğinizi belirleyin. Tek dosya tekil, diğerleri toplu çalışır.</p></div>
  <div class="sources" role="radiogroup" aria-label="Ses kaynağı">
    <label class="source" for="source-upload">
      <input id="source-upload" type="radio" name="sourceKind" value="upload" checked>
      <strong>Tek dosya</strong><span>Tek bir ses dosyasıyla tekil analiz yapar.</span>
    </label>
    <label class="source" for="source-folder">
      <input id="source-folder" type="radio" name="sourceKind" value="folder">
      <strong>Toplu dosya / klasör</strong><span>Birden çok dosyayı veya bir klasörü seçer; her dosya ayrı analiz edilir.</span>
    </label>
    <label class="source" for="source-source">
      <input id="source-source" type="radio" name="sourceKind" value="source">
      <strong>Veri kaynağı</strong><span>Kayıtlı bir klasör kaynağındaki ses dosyalarını seçer.</span>
    </label>
    <label class="source" for="source-library">
      <input id="source-library" type="radio" name="sourceKind" value="library">
      <strong>Kütüphane</strong><span>Kataloğun saklanan referans kayıtlarını analiz eder.</span>
    </label>
  </div>
</section>
<section class="card tool-section" aria-labelledby="processTitle">
  <div class="card-head"><h2 id="processTitle">2 · İşlem</h2><p class="hint">Uygulanacak analiz türünü seçin; toplu kaynaklarda tümü dosya başına sonuç üretir.</p></div>
  <div class="tool-body">
    <div class="modes" role="tablist" aria-label="İşlem türü">
      <button class="mode active" type="button" role="tab" id="mode-identify" aria-controls="workFormPanel" aria-selected="true" tabindex="0" data-mode="identify"><strong>Kişiyi Tanı</strong><span>Sesin kayıtlı kişilerden kime ait olduğunu bulur.</span></button>
      <button class="mode" type="button" role="tab" id="mode-verify" aria-controls="workFormPanel" aria-selected="false" tabindex="-1" data-mode="verify"><strong>Kimlik Doğrula</strong><span>Sesin belirtilen kişiye ait olup olmadığını sınar.</span></button>
      <button class="mode" type="button" role="tab" id="mode-process" aria-controls="workFormPanel" aria-selected="false" tabindex="-1" data-mode="process"><strong>Çoklu Konuşmacı</strong><span>Ses içindeki konuşmacıları ve bölümleri analiz eder.</span></button>
      <button class="mode" type="button" role="tab" id="mode-emotion" aria-controls="workFormPanel" aria-selected="false" tabindex="-1" data-mode="emotion"><strong>Duygu Analizi</strong><span>Akustik duygu ve türetilmiş sentiment skorlarını gösterir.</span></button>
      <button class="mode" type="button" role="tab" id="mode-transcribe" aria-controls="workFormPanel" aria-selected="false" tabindex="-1" data-mode="transcribe"><strong>Konuşmayı Metne Çevir</strong><span>Türkçe konuşmayı seçili STT modeliyle yazıya dönüştürür.</span></button>
    </div>
    <div class="workspace">
      <section class="card" role="tabpanel" id="workFormPanel" aria-labelledby="mode-identify">
        <div class="card-head"><h2 id="formTitle">Kişiyi tanı</h2><div id="formHint" class="hint">Tek konuşmacı içeren bir ses dosyası yükleyin.</div></div>
        <form id="workForm">
          <div id="identityFields" class="fields" hidden>
            <div class="field"><label for="speakerId">Konuşmacı kimliği</label><input id="speakerId" type="text" autocomplete="off" list="speakerOptions" placeholder="Örn. person_001"><datalist id="speakerOptions"></datalist><small>Kimlik doğrulama için hedef konuşmacı seçilir.</small></div>
          </div>
          <div id="metricField" class="field">
            <label for="matchingMetric">Eşleştirme metriği</label>
            <select id="matchingMetric"><option value="">Global varsayılan</option><option value="hybrid">Hibrit (önerilen)</option><option value="cosine">Cosine</option><option value="l2">L2</option><option value="hamming">Hamming</option></select>
            <small>Bu işlem için global ayarı geçici olarak değiştirir.</small>
          </div>
          <div id="uploadPickers">
            <label id="drop" class="drop" for="audioFiles" role="button" tabindex="0" aria-label="Ses dosyası seçin veya buraya sürükleyin">
              <input id="audioFiles" type="file" accept="audio/*,.wav,.flac,.mp3,.ogg,.m4a" hidden>
              <span><span class="upload-icon">↥</span><strong id="dropTitle">Ses dosyası seçin veya buraya sürükleyin</strong><p id="dropHelp">WAV veya FLAC önerilir · En fazla 25 saniye</p></span>
            </label>
          </div>
          <div id="folderPickers" class="fields" hidden>
            <div class="field"><label for="multiFiles">Dosyaları seç</label><input id="multiFiles" class="picker" type="file" accept="audio/*,.wav,.flac,.mp3,.ogg,.m4a" multiple><small>Birden çok ses dosyasını listeleyebilirsiniz.</small></div>
            <div class="field"><label for="folderFiles">Klasör seç</label><input id="folderFiles" class="picker" type="file" accept="audio/*,.wav,.flac,.mp3,.ogg,.m4a" webkitdirectory directory multiple><small>Klasördeki tüm sesler listelenir; alt klasör yolları korunur.</small></div>
          </div>
          <div id="sourcePickers" hidden>
            <div class="field"><label for="sourceDataSource">Veri kaynağı</label><select id="sourceDataSource"></select><small>Yalnızca klasör kaynakları ses dosyası sunar.</small></div>
            <div class="picker-actions"><button type="button" id="sourceFilesAll">Tümünü seç</button><button type="button" id="sourceFilesNone">Seçimi kaldır</button><span id="sourceFilesSummary" class="hint"></span></div>
            <div id="sourceFileList" class="choices" aria-live="polite"></div>
          </div>
          <div id="libraryPickers" hidden>
            <div id="libraryNotice" class="notice" hidden></div>
            <div class="picker-actions"><button type="button" id="libraryFilesAll">Tümünü seç</button><button type="button" id="libraryFilesNone">Seçimi kaldır</button><span id="libraryFilesSummary" class="hint"></span></div>
            <div id="libraryFileList" class="choices" aria-live="polite"></div>
          </div>
          <div id="fileList" class="file-list"></div>
          <div id="message" class="message" role="alert" tabindex="-1"></div>
          <span id="announce" class="sr-only" role="status" aria-live="polite"></span>
          <button id="submit" class="submit" type="submit">Sesi Tanı</button>
        </form>
      </section>
      <aside class="side">
        <section class="card result" aria-live="off"><h2>Sonuç</h2><div id="result" tabindex="-1"><div class="empty">İşlem sonucu burada görünecek.</div></div></section>
        <section class="card speakers"><h2>Kayıtlı konuşmacılar</h2><div id="speakerCount" class="hint">Yükleniyor…</div><div id="speakerList" class="speaker-list"></div></section>
      </aside>
    </div>
  </div>
</section>
<section class="card batch-results" id="batchResults" hidden aria-labelledby="batchTitle">
  <div class="card-head"><h2 id="batchTitle">Toplu analiz sonuçları</h2><div id="batchMeta" class="hint"></div></div>
  <div class="batch-body">
    <div id="batchProgress" class="batch-progress" hidden></div>
    <div class="batch-toolbar">
      <button id="exportCsv" class="csv-export" type="button">CSV olarak dışa aktar</button>
      <button id="retryFailed" class="csv-export" type="button" hidden>Yalnız hatalıları yeniden dene</button>
      <label class="batch-filter-label" for="batchFilter">Sütun filtresi</label>
      <input id="batchFilter" class="filter-input" type="search" placeholder="Dosya, özet veya hata metni" autocomplete="off">
      <span id="batchFilterCount" class="hint" role="status" aria-live="polite"></span>
    </div>
    <div class="batch-table-wrap"><table id="batchTable" class="batch-table" aria-describedby="batchMeta"></table></div>
  </div>
</section>"""

# The script is an IIFE so the tools globals cannot collide with the other
# workspace panels. Element queries that previously matched document-wide
# (``.modes``/``.source``/``.mode``) are scoped to ``#panel-analysis`` because
# the enrollment widget and catalog now live on the same page.
TOOLS_JS = r"""(()=>{
const modeInfo={
  identify:{title:'Kişiyi tanı',hint:'Tek konuşmacı içeren bir ses dosyası yükleyin.',button:'Sesi Tanı',needsId:false},
  verify:{title:'Kimlik doğrula',hint:'Sesin belirttiğiniz kayıtlı konuşmacıya ait olup olmadığını kontrol edin.',button:'Kimliği Doğrula',needsId:true},
  process:{title:'Çoklu konuşmacı analizi',hint:'Kanal ayrımı veya diarization ayarlarına göre tüm konuşmacıları analiz edin.',button:'Sesi Analiz Et',needsId:false},
  emotion:{title:'Akustik duygu analizi',hint:'Duygu sınıfları sesin akustik özelliklerinden çıkarılır; psikolojik teşhis veya metin sentiment analizi değildir.',button:'Duyguyu Analiz Et',needsId:false},
  transcribe:{title:'Türkçe konuşmayı metne çevir',hint:'Ayarlar ekranında etkinleştirilen STT modeli kullanılır; sonuç TXT ve JSON olarak da saklanır.',button:'Metne Çevir',needsId:false}
};
const sourceInfo={
  upload:{hint:'Tek dosya seçin; sonuç tekil olarak gösterilir.',dropHelp:'WAV veya FLAC önerilir · En fazla 25 saniye'},
  folder:{hint:'Dosyaları veya klasörü seçin; her dosya ayrı analiz edilir ve sonuçlar tabloda listelenir.',dropHelp:'WAV veya FLAC önerilir · Dosya sayısı serbest'},
  source:{hint:'Kayıtlı klasör kaynağından analiz edilecek dosyaları işaretleyin.',dropHelp:''},
  library:{hint:'Kataloğun saklanan referans kayıtlarından analiz edilecekleri işaretleyin.',dropHelp:''}
};
let mode='identify', sourceKind='upload', selectedFiles=[], speakers=[], dataSources=[], sourceInventory=[], libraryRecordings=[], selectedSourceFiles=new Set(), selectedLibraryFiles=new Set(), lastSourceRef=null, lastPlaybackToken=null, latestBatch=null, retryFiles=[], retryPaths=[], batchFilterTerm='', batchRows=[];
const $=window.sesatlasDollar;
const escapeHtml=window.sesatlasEsc;
function isBatch(){return sourceKind!=='upload'}
function relativeFilePath(file){const p=(file.webkitRelativePath||file.name).replaceAll('\\','/');const i=p.indexOf('/');return i<0?p:p.slice(i+1)}
function selectedCount(){if(sourceKind==='upload'||sourceKind==='folder')return selectedFiles.length;if(sourceKind==='source')return selectedSourceFiles.size;if(sourceKind==='library')return selectedLibraryFiles.size;return 0}
function setMode(value){
  mode=value; const info=modeInfo[mode];
  document.querySelectorAll('#panel-analysis .mode').forEach(button=>{const selected=button.dataset.mode===mode;button.classList.toggle('active',selected);button.setAttribute('aria-selected',String(selected));button.tabIndex=selected?0:-1});
  $('workFormPanel').setAttribute('aria-labelledby',`mode-${mode}`);
  $('formTitle').textContent=info.title; $('identityFields').hidden=!info.needsId;
  $('metricField').hidden=!['verify','process'].includes(mode);
  updateForm(); clearMessage();
}
function setSource(value){
  sourceKind=value;
  document.querySelectorAll('#panel-analysis .source').forEach(label=>{const input=label.querySelector('input');const active=input.value===value;label.classList.toggle('active',active);});
  $('uploadPickers').hidden=value!=='upload';
  $('folderPickers').hidden=value!=='folder';
  $('sourcePickers').hidden=value!=='source';
  $('libraryPickers').hidden=value!=='library';
  if(value==='upload'&&selectedFiles.length>1)selectedFiles=selectedFiles.slice(0,1);
  $('fileList').hidden=value==='source'||value==='library';
  if(value==='source')loadSourceOptions();
  if(value==='library')loadLibraryRecordings();
  clearMessage();updateForm();renderFiles();
  $('announce').textContent=`Ses kaynağı: ${document.querySelector(`#panel-analysis .source input[value="${value}"]`).closest('.source').querySelector('strong').textContent}.`;
}
function updateForm(){
  const info=modeInfo[mode], sinfo=sourceInfo[sourceKind];
  $('formHint').textContent=info.hint+(isBatch()?' · Toplu çalışır; sonuçlar dosya başına tabloda gösterilir ve CSV olarak dışa aktarılabilir.':'');
  if(sourceKind==='upload'){$('dropTitle').textContent='Ses dosyası seçin veya buraya sürükleyin';$('dropHelp').textContent=sinfo.dropHelp;}
  if(sourceKind==='folder'){$('dropHelp').textContent=sinfo.dropHelp;}
  const count=selectedCount();$('submit').textContent=count&&isBatch()?`${info.button} (${count} dosya)`:info.button;
}
function renderFiles(){
  $('fileList').innerHTML=selectedFiles.map(file=>`<div class="file"><span class="file-name">♪ ${escapeHtml(file.webkitRelativePath||file.name)}<small class="file-size">${(file.size/1024/1024).toFixed(2)} MB</small></span></div>`).join('');
}
function setFiles(fileList){
  const incoming=[...fileList].filter(file=>/\.(wav|flac|mp3|ogg|m4a|aif|aiff|opus)$/i.test(file.name));
  selectedFiles=sourceKind==='upload'?incoming.slice(0,1):incoming;
  renderFiles();updateForm();clearMessage();
  if(incoming.length!==fileList.length){showMessage('Desteklenmeyen dosya türleri atlandı.');}
}
function showMessage(text){$('message').textContent=text;$('message').style.display='block';}
function clearMessage(){if(!$('message'))return;$('message').style.display='none';$('message').textContent='';}
function playOriginal(){if(!window.sesatlasPlayer)return;if(lastSourceRef){sesatlasPlayer.play('/v1/data-sources/'+encodeURIComponent(lastSourceRef.id)+'/audio?path='+encodeURIComponent(lastSourceRef.path),lastSourceRef.path);}else if(lastPlaybackToken){sesatlasPlayer.playUploaded(lastPlaybackToken,'Yüklenen ses');}}
function originalPlayButton(){if(!lastSourceRef&&!lastPlaybackToken)return '';const label=lastSourceRef?lastSourceRef.path:'Yüklenen ses dosyası';return `<div style="margin:10px 0"><button type="button" onclick="sesatlasPlayOriginal()" style="padding:8px 12px;border:1px solid var(--accent);border-radius:9px;background:rgba(73,189,255,.12);color:var(--accent);cursor:pointer;font-weight:700">▶ Orijinal sesi dinle · ${escapeHtml(label)}</button></div>`;}
function stateBadge(text,kind=''){return `<span class="result-state ${kind}">${escapeHtml(text)}</span>`;}
function score(value){return value==null?'—':Number(value).toFixed(4);}
function scoreVisual(value){
  if(value==null)return '<div class="metric"><span>Benzerlik skoru</span><strong>—</strong></div>';
  const raw=Number(value), points=Math.max(0,Math.min(100,raw*100));
  return `<div class="score-visual"><div class="score-ring" style="--score:${points.toFixed(1)}"><div class="score-number">${points.toFixed(1)}<small>puan</small></div></div><div class="score-copy"><strong>Benzerlik puanı</strong><span>Ham skor: ${raw.toFixed(4)}</span><span>0–100 sunum ölçeğidir; olasılık değildir.</span></div></div>`;
}
function technical(data){return `<details><summary>Teknik ayrıntıları göster</summary><pre>${escapeHtml(JSON.stringify(data,null,2))}</pre></details>`;}
function speakerBlock(item,ref){
  const matched=item.decision==='MATCH'; const name=item.identity||(item.speakerLabel?`${item.speakerLabel} · Bilinmiyor`:'Bilinmiyor');
  const nearest=!matched&&item.candidates?.length?`<div class="nearest">En yakın: <strong>${escapeHtml(item.candidates[0].speakerId)}</strong> · ${score(item.candidates[0].score)}</div>`:'';
  return `<div class="speaker-result">${stateBadge(matched?'EŞLEŞTİ':'BİLİNMİYOR',matched?'':'warn')}<div class="identity">${escapeHtml(name)}</div>${nearest}${scoreVisual(item.similarity)}<div class="metric"><span>Metrik</span><strong>${escapeHtml(item.metric||'cosine')}</strong></div>${item.referenceEvidence!=null?`<div class="metric"><span>Reference kanıtı</span><strong>${score(item.referenceEvidence)}</strong></div><div class="metric"><span>Centroid kanıtı</span><strong>${score(item.centroidEvidence)}</strong></div><div class="metric"><span>Aday havuzu</span><strong>${item.candidatePoolSize}</strong></div>`:''}${item.speechDurationSeconds!=null?`<div class="metric"><span>Konuşma süresi</span><strong>${Number(item.speechDurationSeconds).toFixed(2)} sn</strong></div>`:''}${speakerActions(item,ref)}</div>`;
}
function speakerActions(item,ref){
  if(!ref)return '';
  const matched=item.decision==='MATCH';
  const identity=String(item.identity||'');
  const primary=matched
    ? `<button type="button" class="primary" data-act="save-now" data-mode="existing" data-id="${escapeHtml(identity)}">Referans ekle → ${escapeHtml(identity||'Bilinmiyor')}</button><button type="button" data-act="panel-toggle" data-panel="new">Yeni kişi olarak kaydet…</button>`
    : `<button type="button" class="primary" data-act="panel-toggle" data-panel="new">Kataloğa kaydet</button><button type="button" data-act="panel-toggle" data-panel="merge">Birleştir…</button><button type="button" data-act="panel-toggle" data-panel="match"${(item.candidates&&item.candidates.length)?'':' hidden'}>Eşleşme ara</button>`;
  const candidates=(item.candidates||[]).slice(0,6).map(c=>`<div class="sa-cand"><span>${escapeHtml(String(c.speakerId))}</span><strong>${score(c.score)}</strong><button type="button" data-act="merge-pick" data-id="${escapeHtml(String(c.speakerId))}">Birleştir →</button></div>`).join('');
  return `<div class="speaker-actions" data-label="${escapeHtml(String(item.speakerLabel||''))}" data-token="${escapeHtml(String(ref.token||''))}" data-path="${escapeHtml(String(ref.path||''))}" data-nearest="${escapeHtml(String((item.candidates&&item.candidates[0])?item.candidates[0].speakerId:''))}">
    <div class="sa-buttons">${primary}</div>
    <div class="sa-panel" data-panel="new" hidden><input class="sa-name" type="text" maxlength="80" placeholder="Görünen ad (isteğe bağlı)"><button type="button" class="primary" data-act="save" data-mode="newPerson">Kataloğa kaydet</button><button type="button" data-act="panel-close">Vazgeç</button></div>
    <div class="sa-panel" data-panel="merge" hidden><select class="sa-target" aria-label="Kayıtlı konuşmacı seç"></select><button type="button" class="primary" data-act="save" data-mode="existing">Birleştir</button><button type="button" data-act="panel-close">Vazgeç</button></div>
    <div class="sa-panel" data-panel="match" hidden><div class="sa-candidates">${candidates||'<div class="empty">Katalogda yakın eşleşme bulunamadı.</div>'}</div></div>
    <div class="sa-status" role="status" aria-live="polite"></div>
  </div>`;
}
function processRowSpeakerRef(row){
  if(sourceKind==='folder'){
    if(!latestBatch||!latestBatch.retentionToken)return null;
    return {token:latestBatch.retentionToken,path:row.sourcePath||row.file};
  }
  if((sourceKind==='source'||sourceKind==='library')&&row.path)return {path:row.path};
  return null;
}
function processRowDetail(row){
  if(mode!=='process'||row.status!=='COMPLETED')return '';
  const list=row.speakers||[];if(!list.length)return '';
  const ref=processRowSpeakerRef(row);if(!ref)return '';
  return `<div class="batch-row-speakers"><h3 class="batch-row-title">Katalog işlemleri</h3>${list.map(s=>speakerBlock(s,ref)).join('')}</div>`;
}
async function populateMerge(actions,selectedId){
  const select=actions.querySelector('.sa-target');if(!select)return;
  if(!speakers.length)await loadSpeakers();
  select.innerHTML=speakers.length?speakers.map(s=>`<option value="${escapeHtml(String(s.externalId))}">${escapeHtml(String(s.displayName||s.externalId))} · ${escapeHtml(String(s.externalId))}</option>`).join(''):'<option value="">Kayıtlı konuşmacı yok</option>';
  if(selectedId&&[...select.options].some(option=>option.value===selectedId))select.value=selectedId;
}
async function saveDetectedSpeaker(actions,opts){
  const statusEl=actions.querySelector('.sa-status');
  const flags=(text,bad)=>{statusEl.className='sa-status'+(bad?' bad':' good');statusEl.textContent=text;};
  const source={};if(actions.dataset.token)source.token=actions.dataset.token;if(actions.dataset.path)source.path=actions.dataset.path;
  flags('Kaydediliyor…');
  try{
    const data=await window.sesatlasRequest('/v1/process/enroll',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({source,speakerLabel:actions.dataset.label,mode:opts.mode,speakerId:opts.speakerId||null,displayName:opts.displayName||null})});
    const refs=data.referenceCount!=null?` · ${data.referenceCount} referans`:'';const added=data.addedReferenceCount>0?` (+${data.addedReferenceCount} yeni)`:'';const warns=data.warnings&&data.warnings.length?` · uyarı: ${escapeHtml(data.warnings.join('; '))}`:'';
    flags(`✓ ${escapeHtml(String(data.speakerId||''))} olarak kaydedildi${refs}${added}${warns}`);
    if(window.sesatlasWorkspace&&window.sesatlasWorkspace.refreshCatalog)window.sesatlasWorkspace.refreshCatalog();
    speakers=[];loadSpeakers();
  }catch(e){flags(`Kayıt başarısız: ${e.message}`,true);}
}
function wireSpeakerActions(root){
  if(!root)return;
  root.addEventListener('click',async event=>{
    const button=event.target.closest('[data-act]');if(!button)return;
    const actions=event.target.closest('.speaker-actions');if(!actions)return;
    const act=button.dataset.act;const statusEl=actions.querySelector('.sa-status');
    const panels=['new','merge','match'].map(name=>actions.querySelector(`.sa-panel[data-panel="${name}"]`));
    const showPanel=name=>{panels.forEach(p=>{p.hidden=p.dataset.panel!==name;});};
    const closePanels=()=>{panels.forEach(p=>{p.hidden=true;});statusEl.className='sa-status';statusEl.textContent='';};
    if(act==='panel-toggle'){const name=button.dataset.panel;if(name==='merge')await populateMerge(actions,actions.dataset.nearest||'');showPanel(name);const field=actions.querySelector(`.sa-panel[data-panel="${name}"] input, .sa-panel[data-panel="${name}"] select`);if(field)field.focus();return;}
    if(act==='panel-close'){closePanels();return;}
    if(act==='merge-pick'){await populateMerge(actions,button.dataset.id||'');showPanel('merge');return;}
    if(act==='save'||act==='save-now'){
      const mode=button.dataset.mode;
      if(act==='save-now'){closePanels();await saveDetectedSpeaker(actions,{mode,speakerId:button.dataset.id||''});return;}
      const openPanel=panels.find(p=>!p.hidden);
      if(openPanel&&openPanel.dataset.panel==='merge'){
        const speakerId=actions.querySelector('.sa-target').value||'';
        if(!speakerId){statusEl.className='sa-status bad';statusEl.textContent='Lütfen kayıtlı bir konuşmacı seçin.';return;}
        closePanels();await saveDetectedSpeaker(actions,{mode,speakerId});
      }else{
        const displayName=(actions.querySelector('.sa-name').value||'').trim()||null;
        closePanels();await saveDetectedSpeaker(actions,{mode,displayName});
      }
    }
  });
}
function metricResult(item){const matched=item.decision==='MATCH',nearest=item.candidates?.[0];return `<article class="metric-result">${stateBadge(matched?'EŞLEŞTİ':'BİLİNMİYOR',matched?'':'warn')}<div class="identity">${escapeHtml(item.metric)}</div><div class="metric"><span>Sonuç</span><strong>${escapeHtml(item.identity||'Bilinmiyor')}</strong></div><div class="metric"><span>Skor</span><strong>${score(item.similarity)}</strong></div>${!matched&&nearest?`<div class="nearest">En yakın eşleşme: <strong>${escapeHtml(nearest.speakerId)}</strong> · ${score(nearest.score)}</div>`:''}</article>`}
const emotionNames={angry:'Öfkeli',disgusted:'Tiksinmiş',fearful:'Korkulu',happy:'Mutlu',neutral:'Nötr',other:'Diğer',sad:'Üzgün',surprised:'Şaşırmış',unknown:'Bilinmiyor'};
const sentimentNames={positive:'Pozitif',negative:'Negatif',neutral:'Nötr',uncertain:'Belirsiz'};
function emotionBlock(track){const s=track.summary;if(!s)return `<div class="speaker-result">${stateBadge('YETERSİZ KONUŞMA','warn')}<div class="identity">${escapeHtml(track.speakerLabel)}</div></div>`;const scores=Object.entries(s.emotionScores||{}).sort((a,b)=>b[1]-a[1]);return `<div class="speaker-result">${stateBadge(sentimentNames[s.dominantSentiment]||s.dominantSentiment,s.dominantSentiment==='negative'?'bad':s.dominantSentiment==='uncertain'?'warn':'')}<div class="identity">${escapeHtml(track.speakerLabel)} · ${escapeHtml(emotionNames[s.dominantEmotion]||s.dominantEmotion)}</div><div class="metric"><span>Baskın duygu skoru</span><strong>${(Number(s.dominantEmotionScore)*100).toFixed(1)}%</strong></div>${scores.map(([name,value])=>`<div class="metric"><span>${escapeHtml(emotionNames[name]||name)}</span><strong>${(Number(value)*100).toFixed(1)}%</strong></div>`).join('')}<div class="hint">Sentiment, duygu skorlarından türetilmiş kaba bir özettir.</div></div>`;}
function renderResult(data){
  let html='';
  if(mode==='identify') html=data.results?`${stateBadge('4 METRİK')}<div class="metric-results">${data.results.map(metricResult).join('')}</div>`:speakerBlock(data);
  else if(mode==='verify'){const accepted=data.decision==='ACCEPT';html=`${stateBadge(accepted?'DOĞRULANDI':'REDDEDİLDİ',accepted?'':'bad')}<div class="identity">${escapeHtml(data.speakerId)}</div>${scoreVisual(data.similarity)}<div class="metric"><span>Metrik</span><strong>${escapeHtml(data.metric||'cosine')}</strong></div><div class="metric"><span>Reference kanıtı</span><strong>${score(data.referenceEvidence)}</strong></div><div class="metric"><span>Centroid kanıtı</span><strong>${score(data.centroidEvidence)}</strong></div><div class="metric"><span>Karar eşiği (ham skor)</span><strong>${score(data.threshold)}</strong></div>`;}
  else if(mode==='emotion'){const tracks=data.tracks||[];html=`${stateBadge(`${tracks.length} AKIŞ`)}${tracks.length?tracks.map(emotionBlock).join(''):'<div class="empty">Analiz edilebilir konuşma bulunamadı.</div>'}`;}
  else if(mode==='transcribe'){const t=data.transcript||{},segments=t.segments||[];html=`${stateBadge('METNE ÇEVRİLDİ')}<div class="identity">${escapeHtml(t.text||'Metin üretilemedi')}</div><div class="metric"><span>Model</span><strong>${escapeHtml(t.modelName||'—')}</strong></div><div class="metric"><span>İşlem süresi</span><strong>${Number(t.processingTimeSeconds||0).toFixed(3)} sn</strong></div><div class="metric"><span>Segment</span><strong>${segments.length}</strong></div><div class="hint">Çıktı: ${escapeHtml(data.artifacts?.textPath||'—')}</div>`;}
  else {const list=data.speakers||[];html=`${stateBadge(`${list.length} KONUŞMACI`)}${list.length?list.map(item=>speakerBlock(item,{token:lastPlaybackToken})).join(''):'<div class="empty">Konuşmacı bulunamadı.</div>'}`;}
  $('result').innerHTML=originalPlayButton()+html+technical(data);
}
async function loadStatus(){
  try{const response=await fetch('/ready');const data=await response.json();const ready=response.ok;$('ready').className=`ready ${ready?'good':'bad'}`;$('ready').querySelector('span:last-child').textContent=ready?`Hazır · ${data.components?.embedding||'model'}`:'Servis hazır değil';}
  catch{$('ready').className='ready bad';$('ready').querySelector('span:last-child').textContent='Sunucuya ulaşılamıyor';}
}
async function loadSpeakers(){
  try{const data=await window.sesatlasRequest('/v1/speakers');speakers=data.speakers||[];$('speakerCount').textContent=speakers.length?`${speakers.length} kişi kayıtlı`:'Henüz konuşmacı kaydı yok';$('speakerList').innerHTML=speakers.slice(0,12).map(s=>`<span class="speaker-chip">${escapeHtml(s.displayName||s.externalId)}</span>`).join('')+(speakers.length>0?' <a href="/ui/workspace?tab=catalog" style="color:var(--accent);font-weight:700;text-decoration:none">Katalog →</a>':'');$('speakerOptions').innerHTML=speakers.map(s=>`<option value="${escapeHtml(s.externalId)}">${escapeHtml(s.displayName||'')}</option>`).join('');}
  catch(e){$('speakerCount').textContent='Liste alınamadı';}
}
async function loadSourceOptions(){
  const select=$('sourceDataSource');select.innerHTML='<option value="" selected disabled>Kullanılabilir klasör kaynağı yok</option>';
  try{const data=await window.sesatlasRequest('/v1/data-sources');dataSources=data.sources||[];const options=dataSources.filter(s=>s.enabled&&s.managed!==false&&s.sourceType==='folder');select.innerHTML=options.length?options.map(s=>`<option value="${escapeHtml(s.id)}">${escapeHtml(s.name)} · ${escapeHtml(s.sourceType)}</option>`).join(''):select.innerHTML;$('sourceFileList').innerHTML='';sourceInventory=[];if(select.value)await loadSourceFiles();}
  catch(e){showMessage(`Veri kaynakları alınamadı: ${e.message}`)}
}
async function loadSourceFiles(){
  const id=$('sourceDataSource').value;selectedSourceFiles=new Set();$('sourceFileList').innerHTML='';$('sourceFilesSummary').textContent='';if(!id)return;
  try{const data=await window.sesatlasRequest(`/v1/data-sources/${id}/files`);sourceInventory=(data.items||[]).flatMap(group=>(group.files||[]).map(path=>({path,speaker:group.speakerId})));renderSourceFiles();}
  catch(e){showMessage(`Kaynak envanteri alınamadı: ${e.message}`)}
}
function renderSourceFiles(){
  if(!sourceInventory.length){$('sourceFileList').innerHTML='<div class="empty">Kaynakta ses dosyası yok.</div>';updateForm();return;}
  $('sourceFileList').innerHTML=sourceInventory.map(item=>`<label class="file-check"><input type="checkbox" value="${escapeHtml(item.path)}" data-speaker="${escapeHtml(item.speaker)}"><span>${escapeHtml(item.speaker)} · ${escapeHtml(item.path)}</span></label>`).join('');
  $('sourceFilesSummary').textContent=`${sourceInventory.length} dosya bulundu`;
}
function toggleSourceFiles(checked){document.querySelectorAll('#sourceFileList input[type=checkbox]').forEach(input=>{input.checked=checked;if(checked)selectedSourceFiles.add(input.value);else selectedSourceFiles.delete(input.value);});$('sourceFilesSummary').textContent=`${selectedSourceFiles.size} dosya seçildi`;updateForm();}
function selectedSourcePaths(){return [...selectedSourceFiles]}
async function loadLibraryRecordings(){
  selectedLibraryFiles=new Set();$('libraryFileList').innerHTML='';$('libraryFilesSummary').textContent='';$('libraryNotice').hidden=true;
  try{const data=await window.sesatlasRequest('/v1/library/recordings');libraryRecordings=data.speakers||[];
    if(!data.storeReferenceAudio){$('libraryNotice').textContent='Referans ses saklama kapalı: Ayarlar ekranında "Kayıt → Referans sesi sakla" açık değil. Bu seçenekle kütüphane kaynağı kullanılamaz.';$('libraryNotice').hidden=false;return;}
    if(!libraryRecordings.length){$('libraryNotice').textContent='Kütüphanede saklanan referans kayıt yok. Katalogdaki konuşmacılar için referans sesler bu klasörde tutulmuyor.';$('libraryNotice').hidden=false;return;}
    $('libraryFileList').innerHTML=libraryRecordings.flatMap(speaker=>speaker.recordings.map(rec=>`<label class="file-check"><input type="checkbox" value="${escapeHtml(rec.path)}" data-speaker="${escapeHtml(speaker.speakerId)}"><span>${escapeHtml(speaker.displayName||speaker.speakerId)} · ${escapeHtml(rec.path.split('/').pop())}</span><em class="model-chip">${escapeHtml(rec.model)}</em></label>`)).join('');
    const total=libraryRecordings.reduce((sum,s)=>sum+s.recordings.length,0);$('libraryFilesSummary').textContent=`${total} referans kayıt bulundu`;}
  catch(e){$('libraryNotice').textContent=`Kütüphane kayıtları alınamadı: ${e.message}`;$('libraryNotice').hidden=false;}
}
function toggleLibraryFiles(checked){document.querySelectorAll('#libraryFileList input[type=checkbox]').forEach(input=>{input.checked=checked;if(checked)selectedLibraryFiles.add(input.value);else selectedLibraryFiles.delete(input.value);});$('libraryFilesSummary').textContent=`${selectedLibraryFiles.size} kayıt seçildi`;updateForm();}
function selectedLibraryPaths(){return [...selectedLibraryFiles]}
function summarizeRow(row){
  if(row.status!=='COMPLETED')return {status:stateBadge('HATA','bad'),summary:escapeHtml(row.error||''),csv:'-'};
  let summary='',csv='';
  if(mode==='identify'){summary=`${escapeHtml(row.identity||'Bilinmiyor')} · ${score(row.similarity)} · ${escapeHtml(row.decision||'')}`;csv=`${row.identity||'?'}|${score(row.similarity)}|${row.decision||''}`;}
  else if(mode==='verify'){summary=`${escapeHtml(row.decision||'')} · ${escapeHtml(row.speakerId||'')} · ${score(row.similarity)}`;csv=`${row.decision||''}|${row.speakerId||''}|${score(row.similarity)}`;}
  else if(mode==='process'){summary=`${(row.speakers||[]).length} konuşmacı`;csv=summary;}
  else if(mode==='emotion'){const track=(row.tracks||[])[0];if(track&&track.summary){summary=`${escapeHtml(emotionNames[track.summary.dominantEmotion]||track.summary.dominantEmotion)} · ${(Number(track.summary.dominantEmotionScore||0)*100).toFixed(1)}%`;csv=`${track.summary.dominantEmotion||''}|${(Number(track.summary.dominantEmotionScore||0)*100).toFixed(1)}%`;}else{summary='Konuşma bulunamadı';csv='konuşma yok';}}
  else if(mode==='transcribe'){const text=String((row.transcript||{}).text||'').slice(0,140);summary=escapeHtml(text||'Metin üretilemedi');csv=text;}
  return {status:stateBadge('TAMAM'),summary,csv};
}
function batchRowText(row){
  const cell=summarizeRow(row);
  return `${row.file||''} ${cell.csv||''} ${row.error||''}`.toLowerCase();
}
function renderBatchTable(){
  const visible=batchFilterTerm?batchRows.filter(row=>batchRowText(row).includes(batchFilterTerm)):batchRows;
  $('batchFilterCount').textContent=batchFilterTerm?`${visible.length}/${batchRows.length} satır`:'';
  $('batchTable').innerHTML=`<thead><tr><th scope="col">Dosya</th><th scope="col">Durum</th><th scope="col">Özet</th><th scope="col">Detay</th></tr></thead><tbody>${visible.map(row=>{const cell=summarizeRow(row);const detail=processRowDetail(row);return `<tr><td class="batch-file">${escapeHtml(row.file)}</td><td>${cell.status}</td><td><div class="batch-summary">${cell.summary}</div></td><td><details><summary>${row.status==='COMPLETED'?(detail?'Sonuç ve katalog işlemleri':'Teknik ayrıntı'):'Hata ayrıntısı'}</summary>${detail}<pre>${escapeHtml(JSON.stringify(row,null,2))}</pre></details></td></tr>`;}).join('')||'<tr><td colspan="4" class="batch-empty">Eşleşen satır yok.</td></tr>'}</tbody>`;
  wireSpeakerActions($('batchResults'));
}
function renderBatch(body){
  latestBatch=body;batchRows=body.results||[];
  $('batchResults').hidden=false;
  $('batchMeta').textContent=`Toplam ${body.total} dosya · ${body.completed} tamamlandı · ${body.failed} hata · İşlem: ${modeInfo[mode].title}`;
  renderBatchTable();
  // "Retry failed only" re-runs exactly the failed rows; the originals stay
  // staged so the retry resolves the same files/paths the failed run used.
  const failed=batchRows.filter(row=>row.status!=='COMPLETED');
  retryFiles=[];retryPaths=[];
  if(failed.length){
    if(sourceKind==='folder'){
      const wanted=new Set(failed.map(row=>row.sourcePath||row.file));
      retryFiles=selectedFiles.filter(file=>wanted.has(file.webkitRelativePath||file.name)||wanted.has(relativeFilePath(file)));
    }else{
      retryPaths=failed.map(row=>row.sourcePath||row.file).filter(Boolean);
    }
  }
  $('retryFailed').hidden=!(failed.length&&(retryFiles.length||retryPaths.length));
  $('announce').textContent=`Toplu analiz tamamlandı: ${body.completed} tamamlandı, ${body.failed} hata.`;
  $('batchTitle').focus();
}
function csvCell(value){const text=String(value??'');return /[;"\n]/.test(text)?'"'+text.replace(/"/g,'""')+'"':text;}
function exportCsv(){
  if(!latestBatch)return;
  const lines=[['dosya','durum','özet','hata','kayıt'],...(latestBatch.results||[]).map(row=>[row.file,row.status,summarizeRow(row).csv,row.error||'',JSON.stringify(row)])];
  const csv=lines.map(line=>line.map(csvCell).join(';')).join('\r\n');
  const blob=new Blob(['\ufeff'+csv],{type:'text/csv;charset=utf-8'});
  const url=URL.createObjectURL(blob);const anchor=document.createElement('a');
  anchor.href=url;anchor.download=`sesatlas-${mode}-${new Date().toISOString().slice(0,10)}.csv`;
  document.body.appendChild(anchor);anchor.click();anchor.remove();URL.revokeObjectURL(url);
  $('announce').textContent='CSV dışa aktarıldı.';
}
window.sesatlasTabs(document.querySelector('#panel-analysis .modes'),button=>setMode(button.dataset.mode));
document.querySelectorAll('#panel-analysis .source input').forEach(input=>input.addEventListener('change',()=>{if(input.checked)setSource(input.value);}));
window.sesatlasDropKeys($('drop'),()=>$('audioFiles').click());
$('audioFiles').onchange=event=>setFiles(event.target.files);
$('multiFiles').onchange=event=>setFiles(event.target.files);
$('folderFiles').onchange=event=>setFiles(event.target.files);
$('sourceDataSource').onchange=()=>{selectedSourceFiles=new Set();loadSourceFiles();};
$('sourceFilesAll').onclick=()=>toggleSourceFiles(true);
$('sourceFilesNone').onclick=()=>toggleSourceFiles(false);
$('libraryFilesAll').onclick=()=>toggleLibraryFiles(true);
$('libraryFilesNone').onclick=()=>toggleLibraryFiles(false);
$('sourceFileList').onchange=event=>{const input=event.target;if(input.checked)selectedSourceFiles.add(input.value);else selectedSourceFiles.delete(input.value);$('sourceFilesSummary').textContent=`${selectedSourceFiles.size} dosya seçildi`;updateForm();};
$('libraryFileList').onchange=event=>{const input=event.target;if(input.checked)selectedLibraryFiles.add(input.value);else selectedLibraryFiles.delete(input.value);$('libraryFilesSummary').textContent=`${selectedLibraryFiles.size} kayıt seçildi`;updateForm();};
$('exportCsv').onclick=exportCsv;
wireSpeakerActions($('result'));
['dragenter','dragover'].forEach(name=>$('drop').addEventListener(name,event=>{event.preventDefault();$('drop').classList.add('drag');}));
['dragleave','drop'].forEach(name=>$('drop').addEventListener(name,event=>{event.preventDefault();$('drop').classList.remove('drag');}));
$('drop').addEventListener('drop',event=>setFiles(event.dataTransfer.files));
function buildBatchPost(files,paths,speakerId){
  if(sourceKind==='folder'){
    const form=new FormData();form.append('operation',mode);
    files.forEach(file=>form.append('relative_paths',file.webkitRelativePath||file.name));
    files.forEach(file=>form.append('audio_files',file));
    if(mode==='verify')form.append('speaker_id',speakerId);
    if(['verify','process'].includes(mode)&&$('matchingMetric').value)form.append('metric',$('matchingMetric').value);
    return window.sesatlasRequest('/v1/analysis/batch',{method:'POST',body:form});
  }
  const source=sourceKind==='source'?{type:'data-source',id:$('sourceDataSource').value}:{type:'library'};
  return window.sesatlasRequest('/v1/analysis/batch',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({operation:mode,source,paths,speakerId:speakerId||null,metric:(['verify','process'].includes(mode)&&$('matchingMetric').value)||null})});
}
function runBatch(files,paths,speakerId,heading){
  latestBatch=null;
  $('batchResults').hidden=false;$('batchResults').setAttribute('aria-busy','true');
  $('batchMeta').textContent=`${heading} · ${modeInfo[mode].title} · başlatılıyor…`;
  $('batchTable').innerHTML='';
  $('batchFilter').value='';batchFilterTerm='';$('batchFilterCount').textContent='';
  $('retryFailed').hidden=true;
  $('batchProgress').hidden=false;
  $('batchProgress').innerHTML='<div class="jobbar"><div class="jobbar-track"><div class="jobbar-fill" style="width:3%"></div></div><span class="jobbar-text">İş başlatılıyor…</span></div>';
  const progress=$('batchProgress');
  const post=buildBatchPost(files,paths,speakerId);
  const onTick=job=>{
    const fill=progress.querySelector('.jobbar-fill');
    if(fill)fill.style.width=`${Math.max(3,Number(job.percent||0)).toFixed(1)}%`;
    const text=progress.querySelector('.jobbar-text');
    if(text)text.textContent=`${window.sesatlasJobPhase[job.phase]||'İş'} ${job.done}/${job.total} · %${Number(job.percent||0).toFixed(1)} · ${Number(job.elapsedSeconds||0).toFixed(0)} sn${job.errors?` · ${job.errors} hata`:''}${job.currentFile?` · ${String(job.currentFile)}`:''}`;
    $('batchMeta').textContent=`${heading} · ${job.done}/${job.total} dosya`;
  };
  const onSettled=(value,error)=>{
    if(error){
      const message=(error&&error.message)||String(error);
      showMessage(message);
      $('batchMeta').textContent=`${heading} başarısız: ${message}`;
      $('announce').textContent='Toplu işlem tamamlanamadı.';
    }else{
      renderBatch(value);$('batchResults').scrollIntoView({behavior:'smooth',block:'start'});
    }
    $('batchProgress').hidden=true;
    $('batchResults').removeAttribute('aria-busy');
  };
  const onIdle=idle=>{const text=progress.querySelector('.jobbar-text');if(text)text.textContent+=` · sonuçlar hazırlanıyor (${Number(idle).toFixed(0)} sn)`;};
  if(window.sesatlasRunWithProgress){window.sesatlasRunWithProgress(post,onTick,onSettled,onIdle);}
  else{post.then(value=>onSettled(value,null),error=>onSettled(null,error));}
}
$('retryFailed').onclick=()=>{
  if(!retryFiles.length&&!retryPaths.length)return;
  $('retryFailed').disabled=true;$('submit').disabled=true;
  try{runBatch(retryFiles,retryPaths,$('speakerId').value.trim(),'Yalnız hatalılar tekrar çalışıyor');}
  finally{$('retryFailed').disabled=false;$('submit').disabled=false;}
};
$('batchFilter').addEventListener('input',event=>{batchFilterTerm=event.target.value.trim().toLowerCase();renderBatchTable();});
$('workForm').onsubmit=async event=>{
  event.preventDefault();clearMessage();const info=modeInfo[mode];
  const speakerId=$('speakerId').value.trim();
  if(info.needsId&&!speakerId){showMessage('Lütfen konuşmacı kimliğini girin.');return;}
  $('submit').disabled=true;$('submit').textContent='İşleniyor…';
  try{
    if(sourceKind==='upload'){
      if(!selectedFiles.length){showMessage('Lütfen önce bir ses dosyası seçin.');return;}
      const form=new FormData();
      const endpoint=mode==='identify'?'/v1/identify':mode==='verify'?'/v1/verify':mode==='emotion'?'/v1/emotion':mode==='transcribe'?'/v1/transcribe':'/v1/process';
      if(mode==='verify')form.append('speaker_id',speakerId);
      if(mode==='identify')form.append('all_metrics','true');else if(['verify','process'].includes(mode)&&$('matchingMetric').value)form.append('metric',$('matchingMetric').value);
      form.append('audio_file',selectedFiles[0]);
      $('result').innerHTML='<div class="empty">Ses analiz ediliyor. İlk model yüklemesi biraz sürebilir…</div>';
      const data=await window.sesatlasRequest(endpoint,{method:'POST',body:form});
      lastSourceRef=null;lastPlaybackToken=data&&data.playbackToken||null;
      renderResult(data);$('announce').textContent='İşlem tamamlandı.';$('result').focus();
    }else{
      if(sourceKind==='folder'&&!selectedFiles.length){showMessage('Lütfen önce analiz edilecek dosyaları seçin.');return;}
      if(sourceKind==='source'&&!selectedSourceFiles.size){showMessage('Lütfen analiz edilecek dosyaları seçin.');return;}
      if(sourceKind==='library'&&!selectedLibraryFiles.size){showMessage('Lütfen analiz edilecek kayıtları seçin.');return;}
      if(sourceKind==='folder')runBatch(selectedFiles,null,speakerId,'İşlem');
      else if(sourceKind==='source')runBatch(null,[...selectedSourceFiles],speakerId,'İşlem');
      else runBatch(null,[...selectedLibraryFiles],speakerId,'İşlem');
    }
  }
  catch(error){showMessage(error.message);if(sourceKind==='upload'){$('result').innerHTML=`<div class="empty">İşlem tamamlanamadı.<br>${escapeHtml(error.message)}</div>`;}else{$('batchMeta').textContent=`İşlem tamamlanamadı: ${error.message}`;$('batchProgress').hidden=true;$('batchResults').removeAttribute('aria-busy');$('batchResults').scrollIntoView({behavior:'smooth',block:'start'});}$('announce').textContent=`İşlem tamamlanamadı. ${error.message}`;}
  finally{$('submit').disabled=false;updateForm();}
};
setMode('identify');setSource('upload');loadStatus();loadSpeakers();loadSourceOptions();
window.sesatlasPlayOriginal=playOriginal;
window.sesatlasAnalysis={refresh:()=>{loadStatus();loadSpeakers();loadSourceOptions();}};
})();"""
