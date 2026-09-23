# ruff: noqa: E501
"""Shared speaker-registration widget (Library "Kayıt" tab).

Self-contained HTML fragment + IIFE script embedded in ``ui/library.py``.
Every element id carries an ``en-`` prefix and the script exposes
``window.sesatlasEnrollment`` so it can coexist with the catalog script and
the page-level tab logic on the same page. The Sources page links into this
widget through ``/ui/library?tab=register&source=<id>``; the library page
calls :func:`preselectSource` for that deep link.
"""

ENROLLMENT_WIDGET_HTML = r"""<div class="modes en-modes" id="en-modes" role="tablist" aria-label="Kayıt türü">
  <button class="mode active" type="button" data-en-mode="enroll"><strong>Konuşmacı Kaydet</strong><span>Bir kişiyi referans sesleriyle sisteme ekler.</span></button>
  <button class="mode" type="button" data-en-mode="bulk"><strong>Toplu Kayıt</strong><span>Klasör/CSV manifesti veya kayıtlı veri kaynağından çoklu ekleme.</span></button>
  <button class="mode" type="button" data-en-mode="register"><strong>Kayıt Kaydet</strong><span>Tek ses kaydını diyarlaşıp her konuşmacıyı ayrı ayrı kaydeder.</span></button>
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
          <label for="en-batchSpeakers">Tespit edilen kişiler</label>
          <select id="en-batchSpeakers" multiple></select>
          <small>Ctrl/Cmd ile birden çok kişi seçebilirsiniz.</small>
        </div>
        <div id="en-gsmField" class="field" hidden>
          <label for="en-gsmMode">Kayıt biçimi</label>
          <select id="en-gsmMode">
            <option value="roles">Rol bazlı (müşteri / çağrı merkezi)</option>
            <option value="split">Diyarlaşarak kaydet (544111_s1, ...)</option>
          </select>
          <div id="en-gsmInfo" class="hint"></div>
          <div id="en-gsmList"></div>
        </div>
      </div>
      <label id="en-drop" class="drop" for="en-audioFiles">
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
      <div id="en-fileList" class="file-list"></div>
      <div id="en-message" class="message"></div>
      <button id="en-submit" class="submit" type="submit">Konuşmacıyı Kaydet</button>
    </form>
  </section>
  <aside class="side">
    <section class="card result" aria-live="polite">
      <h2>Sonuç</h2>
      <div id="en-result"><div class="empty">Kayıt sonucu burada görünecek.</div></div>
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
  register:{title:'Kayıt kaydet',hint:'Tek bir ses kaydı diyarlaşır; her konuşmacı kayıt türevli kimliklerle kaydedilir.',button:'Kaydı Kaydet',multiple:false,needsId:false},
  bulk:{title:'Toplu konuşmacı kaydı',hint:'Kullanıcı klasörlerini veya CSV manifestini seçin; kayıtlı veri kaynağı da kullanılabilir.',button:'Toplu Kaydı Başlat',multiple:true,needsId:false}
};
let mode='enroll',selectedFiles=[],speakers=[],dataSources=[],sourceInventory=[],gsmInventory=null,quickConfig=null,quickSaving=0,quickStatusTimer=0;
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
  $('en-identityFields').hidden=!info.needsId;
  $('en-displayField').hidden=!['enroll','register'].includes(mode);
  $('en-bulkFields').hidden=mode!=='bulk';
  $('en-audioFiles').multiple=info.multiple;selectedFiles=[];$('en-audioFiles').value='';renderFiles();clearMessage();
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
  $('en-batchSource').parentElement.hidden=registered;
  $('en-batchManifestField').hidden=mode!=='bulk'||registered||!manifest;
  $('en-batchDataSourceField').hidden=!registered;
  $('en-batchSelectionField').hidden=!registered||gsm;
  $('en-batchLimitField').hidden=!registered||gsm||$('en-batchSelection').value!=='count';
  $('en-batchSpeakersField').hidden=!registered||gsm||$('en-batchSelection').value!=='selected';
  $('en-gsmField').hidden=!registered||!gsm;
  $('en-drop').hidden=mode==='bulk'||registered;
  $('en-folderPickerField').hidden=mode!=='bulk'||registered;
  if(registered)$('en-formHint').textContent='Seçili veri kaynağındaki mevcut içerik yeniden yüklenmeden kataloğa kaydedilir.';
}
function renderFiles(){
  const box=$('en-fileList');
  if(!selectedFiles.length){box.innerHTML='';return}
  box.innerHTML=selectedFiles.slice(0,120).map((file,index)=>`<div class="file"><strong>${escapeHtml(file.name)}</strong><span>${(file.size/1024/1024).toFixed(1)} MB</span></div>`).join('')+(selectedFiles.length>120?`<div class="file">… ve ${selectedFiles.length-120} dosya daha</div>`:'');
}
function addFiles(list){const files=[...list].filter(file=>file&&(file.name.endsWith('.wav')||file.name.endsWith('.flac')||file.name.endsWith('.mp3')||file.name.endsWith('.ogg')||file.name.endsWith('.m4a')||file.type.startsWith('audio')));if(files.length){selectedFiles=modeInfo[mode].multiple?selectedFiles.concat(files):files.slice(0,1)}renderFiles();clearMessage()}
async function loadSpeakers(){
  try{
    const data=await parseResponse(await fetch('/v1/speakers?status=active'));
    speakers=Array.isArray(data)?data:(data&&data.items)||[];
    $('en-speakerCount').textContent=`${speakers.length} aktif konuşmacı`;
    $('en-speakerList').innerHTML=(speakers.length?speakers.slice(0,60).map(s=>`<div class="speaker-chip"><strong>${escapeHtml(s.displayName||s.externalId)}</strong><span>${escapeHtml(s.externalId)}</span></div>`).join(''):'<div class="empty">Henüz kayıtlı konuşmacı yok.</div>')+(speakers.length>60?`<div class="empty">… ve ${speakers.length-60} kişi daha</div>`:'')+(speakers.length?' <a href="/ui/library?tab=catalog" style="color:var(--accent);font-weight:700;text-decoration:none">Katalog →</a>':'');
    $('en-speakerOptions').innerHTML=speakers.map(s=>`<option value="${escapeAttr(s.externalId)}">${escapeHtml(s.displayName||'')}</option>`).join('');
  }catch(error){$('en-speakerCount').textContent=`Konuşmacılar alınamadı: ${error.message}`}
}
async function loadDataSources(){
  try{
    const data=await parseResponse(await fetch('/v1/data-sources'));
    dataSources=Array.isArray(data)?data:(data&&data.items)||[];
    $('en-batchDataSource').innerHTML=dataSources.filter(s=>s.sourceType==='folder').map(s=>`<option value="${escapeAttr(s.id)}">${escapeHtml(s.name)}</option>`).join('')||'<option value="">Etkin klasör kaynağı yok</option>';
  }catch(error){showMessage(`Veri kaynakları alınamadı: ${error.message}`)}
}
function renderGsmPicker(phones,warnings){
  const totalValid=phones.reduce((sum,item)=>sum+item.validCount,0);
  $('en-gsmInfo').textContent=`${phones.length} telefon · ${totalValid} geçerli kayıt${(warnings&&warnings.length)?` · ⚠ ${warnings.length} uyarı (ilk: ${warnings[0]})`:''}`;
  $('en-gsmList').innerHTML=(phones.length?phones.map(p=>{const skipped=p.fileCount-p.validCount;const dirs=[p.gelenCount?`gelen: ${p.gelenCount}`:'',p.gidenCount?`giden: ${p.gidenCount}`:''].filter(Boolean).join(' · ');return `<label class="pick"><input type="checkbox" class="en-ephone" value="${escapeAttr(p.phone)}"${p.validCount?' checked':''}> <b>${escapeHtml(p.phone)}</b><span class="muted">${p.validCount}/${p.fileCount} kayıt${dirs?` · ${dirs}`:''}</span>${skipped?`<span class="chip">⚠ ${skipped} atlandı</span>`:''}${p.validCount?'':'<span class="chip">kayıt yapılamaz</span>'}</label>`}).join(''):'<div class="empty">Kayıt yapılabilir telefon numarası yok.</div>')+(phones.length?`<div class="pick"><label style="flex:1"><span>Tümünü seç/bırak</span><button type="button" id="en-gsmAll" style="width:100%;margin-top:4px">Seçimi ters çevir</button></label></div>`:'');
  const all=$('en-gsmAll');
  if(all)all.onclick=()=>{const boxes=[...document.querySelectorAll('#en-gsmList .en-ephone')];const anyOff=boxes.some(box=>!box.checked);boxes.forEach(box=>{if(box.validCount!==0)box.checked=anyOff})};
}
async function loadBatchInventory(){
  const id=$('en-batchDataSource').value;
  sourceInventory=[];gsmInventory=null;$('en-batchSpeakers').innerHTML='';
  if(!id)return;
  try{
    const data=await parseResponse(await fetch(`/v1/data-sources/${encodeURIComponent(id)}/inventory`));
    if((data.folderLayout||'')==='gsm'){
      gsmInventory={phones:data.phones||[],warnings:data.warnings||[]};
      renderGsmPicker(gsmInventory.phones,gsmInventory.warnings);
    }else{
      sourceInventory=data.items||[];
      $('en-batchSpeakers').innerHTML=sourceInventory.map(s=>`<option value="${escapeAttr(s.speakerId)}">${escapeHtml(s.displayName||s.speakerId)} · ${s.fileCount??s.profileCount??0} dosya</option>`).join('');
    }
    updateBulkControls();
  }catch(error){showMessage(`Envanter alınamadı: ${error.message}`)}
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
async function settleWork(responsePromise){
  try{
    const data=await parseResponse(await responsePromise);
    renderResult(data);
    await loadSpeakers();
    if(window.sesatlasLibrary&&typeof window.sesatlasLibrary.refreshCatalog==='function')window.sesatlasLibrary.refreshCatalog();
    clearMessage();
  }catch(error){
    const message=friendlyError(error);
    showMessage(message);
    $('en-result').innerHTML=`<div class="empty">İşlem tamamlanamadı.<br>${escapeHtml(message)}</div>`;
  }finally{
    $('en-submit').disabled=false;$('en-submit').textContent=modeInfo[mode].button;
  }
}
function buildRegisteredBulkPayload(){
  if(gsmInventory){
    const phones=[...document.querySelectorAll('#en-gsmList .en-ephone:checked')].map(box=>box.value);
    return {selection:'selected',speakerIds:phones,gsmMode:$('en-gsmMode').value};
  }
  const selection=$('en-batchSelection').value;
  return {selection,limit:Number($('en-batchLimit').value)||10,speakerIds:[...$('en-batchSpeakers').selectedOptions].map(option=>option.value)};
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
function jobControls(job){
  if(job.state==='cancelled')return '<div class="jobctl"><span class="hint">İş durduruldu.</span></div>';
  if(job.phase==='upload')return '<div class="jobctl"><button type="button" disabled>Duraklat</button><button type="button" disabled>Durdur</button><span class="hint">Dosyalar yükleniyor; duraklatma ve durdurma yükleme tamamlandığında etkinleşir.</span></div>';
  const toggle=job.state==='paused'?'<button type="button" data-jobact="resume">Devam</button>':'<button type="button" data-jobact="pause">Duraklat</button>';
  const note=job.state==='paused'?'<span class="hint">Duraklatıldı; devam edilene kadar bekliyor.</span>':'';
  return `<div class="jobctl">${toggle}<button type="button" data-jobact="stop" class="danger">Durdur</button>${note}</div>`;
}
function jobProgress(job){
  const hint=job.phase==='upload'?'Dosyalar sunucuya yükleniyor; bu aşamada kontroller kullanılamaz…':'Konuşmacılar kaydediliyor; bu sekmeyi kapatmayın…';
  return `${jobControls(job)}${window.sesatlasJobBar?window.sesatlasJobBar(job):''}<div class="empty">${hint}</div>`;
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
  if(registeredBulk&&gsmInventory&&!document.querySelectorAll('#en-gsmList .en-ephone:checked').length){showMessage('Lütfen en az bir telefon numarası seçin.');return}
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
    selectedFiles.forEach(file=>{
      const parts=(file.webkitRelativePath||file.name).replaceAll('\\','/').split('/').filter(Boolean);
      const relativePath=parts.length>1?parts.slice(1).join('/'):parts[0];
      form.append('audio_files',file,file.name);
      form.append('relative_paths',relativePath);
    });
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
document.querySelectorAll('#en-modes .mode').forEach(button=>{button.onclick=()=>setMode(button.dataset.enMode)});
$('en-audioFiles').addEventListener('change',event=>addFiles(event.target.files));
$('en-folderPicker').addEventListener('change',event=>addFiles(event.target.files));
['dragover','drop'].forEach(type=>$('en-drop').addEventListener(type,event=>{event.preventDefault();if(type==='drop')addFiles(event.dataTransfer.files)}));
$('en-batchOrigin').addEventListener('change',updateBulkControls);
$('en-batchSource').addEventListener('change',updateBulkControls);
$('en-batchSelection').addEventListener('change',updateBulkControls);
$('en-batchDataSource').addEventListener('change',loadBatchInventory);
$('en-hardFilter').addEventListener('change',()=>{syncQuickFields();saveQuickSettings()});
$('en-hardMin').addEventListener('change',saveQuickSettings);
$('en-hardTail').addEventListener('change',saveQuickSettings);
$('en-result').addEventListener('click',async event=>{
  const button=event.target.closest('[data-jobact]');
  if(!button||button.disabled)return;
  button.disabled=true;
  try{
    await parseResponse(await fetch(`/v1/jobs/${button.dataset.jobact}`,{method:'POST'}));
  }catch(error){showMessage(friendlyError(error))}
  finally{button.disabled=false}
});
async function preselectSource(id){
  setMode('bulk');
  $('en-batchOrigin').value='source';
  updateBulkControls();
  if(!dataSources.length)await loadDataSources();
  const select=$('en-batchDataSource');
  if([...select.options].some(option=>option.value===id))select.value=id;
  await loadBatchInventory();
}
window.sesatlasEnrollment={preselectSource};
setMode('enroll');loadSpeakers();loadDataSources();loadQuickSettings();
})();"""
