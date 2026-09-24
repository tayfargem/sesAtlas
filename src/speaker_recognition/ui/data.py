# ruff: noqa: E501
"""Local data-source inventory panel for the workspace "Kaynaklar" tab.

The content is a self-contained fragment: element ids are unique on the
workspace page (``status`` is ``ds-status`` so it cannot collide with the
catalog status line) and the script is an IIFE that talks only through ids or a
delegated ``data-ds`` click handler scoped to ``#panel-sources``, keeping the
global namespace clean next to the global-scope catalog script.
"""

# Panel content for the workspace page; the surrounding page owns shell, intro
# and player. The static form controls carry ids and are wired by DATA_JS;
# rendered source cards use ``data-ds`` actions.
DATA_MAIN_HTML = r"""<h2>Veri Kaynakları</h2><p class="lead">Ses klasörlerini ve konuşmacı veritabanlarını tek envanterde izleyin.</p>
<div class="panel form">
  <input id="name" placeholder="Kaynak adı">
  <select id="type"><option value="folder">Ses klasörü</option><option value="database">SQLite veritabanı</option></select>
  <select id="layout" title="Klasör iç yapısı: düz kişi klasörleri veya GSM stereo telefon kayıtları"><option value="auto">Yerleşim: otomatik algıla</option><option value="flat">Düz konuşmacı klasörleri</option><option value="gsm">GSM stereo telefon kayıtları</option></select>
  <input id="path" placeholder="Tam yerel dosya veya klasör yolu">
  <input id="pattern" placeholder="Konuşmacı deseni (regex, örn. ^([^-]+)-\d{8}-[^-]+$)">
  <button type="button" id="preview">Önizle</button>
  <button type="button" id="choose">Dosya yöneticisi</button>
  <button type="button" id="add" class="primary">Kaynak ekle</button>
  <div id="patternHelpAdd" class="pattern-help"></div>
</div>
<div id="editor" class="panel form edit-form hidden">
  <input id="editName" placeholder="Kaynak adı">
  <select id="editType"><option value="folder">Ses klasörü</option><option value="database">SQLite veritabanı</option></select>
  <select id="editLayout"><option value="flat">Düz konuşmacı klasörleri</option><option value="gsm">GSM stereo telefon kayıtları</option></select>
  <input id="editPath" placeholder="Yeni yerel yol">
  <input id="editPattern" placeholder="Konuşmacı deseni (regex)">
  <button type="button" id="editPreview">Önizle</button>
  <button type="button" id="editChoose">Dosya yöneticisi</button>
  <span class="actions editor-actions"><button type="button" id="editSave" class="primary">Kaydet</button><button type="button" id="editCancel">İptal</button></span>
  <div id="patternHelpEdit" class="pattern-help"></div>
</div>
<div id="ds-status"></div>
<section id="sources" class="sources"></section>"""

DATA_JS = r"""(()=>{
const $=id=>document.getElementById(id),esc=v=>String(v??'').replace(/[&<>'"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;',"'":'&#39;','"':'&quot;'}[c])),size=n=>{let v=Number(n||0),u='B';for(const x of ['KB','MB','GB']){if(v<1024)break;v/=1024;u=x}return `${v.toFixed(1)} ${u}`},duration=n=>{n=Math.round(Number(n||0));return `${Math.floor(n/3600)}s ${Math.floor(n%3600/60)}dk ${n%60}sn`};
async function request(url,options){const r=await fetch(url,options);const d=await r.json();if(!r.ok)throw new Error(typeof d.detail==='string'?d.detail:JSON.stringify(d.detail));return d}
function onTypeChange(typeId,layoutId){const folder=$(typeId).value==='folder';$(layoutId).style.display=folder?'':'none'}
function onLayoutChange(layoutId,patternId){const gsm=$(layoutId).value==='gsm';const pat=$(patternId);if(pat)pat.style.display=gsm?'none':'';}
const PATTERN_EXAMPLES=[['kisi-20240115-ab12','^([^-]+)-\\d{8}-[^-]+$','VoxForge: oturum klasörünü kişiye çevirir'],['TR-kisi-20240115-ab12','^(?:[A-Za-z]{2}-)?([^-]+)-\\d{8}-[^-]+$','Dil önekli VoxForge (TR- atılır)'],['kisi_oturum01','^([^_]+)_.*$','Alt çizgi öncesi kısım kimliktir'],['001-kisi','^\\d+-(.+)$','Baştaki sayısal öneki atar']];
function patternExamplesHtml(patternId){return `<b>Konuşmacı deseni:</b> birinci seviye klasör adına uygulanır, ilk parantez grubu konuşmacı kimliğidir; eşleşmeyen klasörler tamamen atlanır. Her klasör tek kişiyse boş bırakın.<div class="pattern-examples">${PATTERN_EXAMPLES.map((x,i)=>`<div class="pex"><code>${esc(x[1])}</code><span>örn: ${esc(x[0])}</span><span class="muted">${esc(x[2])}</span><button type="button" data-ds="example" data-index="${i}" data-target="${patternId}">Kullan</button></div>`).join('')}</div>`}
function applyExample(index,patternId){$(patternId).value=PATTERN_EXAMPLES[index][1];const pathId=patternId==='pattern'?'path':'editPath';if($(pathId).value.trim())previewSpeakers(pathId,patternId)}
let sources=[],editing=null;function render(items){sources=items;$('sources').innerHTML=items.length?items.map(s=>`<article class="source"><div class="source-head"><div><strong>${esc(s.name)}</strong><div class="muted">${esc(s.sourceType)}${s.sourceType==='folder'&&s.folderLayout&&s.folderLayout!=='flat'?' <span class="chip" title="Klasör yerleşimi">GSM stereo</span>':''} · ${esc(s.path)}</div>${s.speakerIdPattern?`<div style="margin-top:6px"><span class="chip" title="Konuşmacı kimliği deseni">regex: ${esc(s.speakerIdPattern)}</span></div>`:''}</div><span>${s.enabled?'Etkin':'Devre dışı'}</span></div><div class="stats"><div class="stat"><span>DOSYA</span><strong>${s.stats.fileCount??0}</strong></div><div class="stat"><span>${s.folderLayout==='gsm'?'TELEFON':'KONUŞMACI'}</span><strong>${s.folderLayout==='gsm'?s.stats.phoneCount??Math.round((s.stats.speakerCount??0)/2):s.stats.speakerCount??0}</strong></div><div class="stat"><span>TOPLAM BOYUT</span><strong>${size(s.stats.totalBytes)}</strong></div><div class="stat"><span>TOPLAM SÜRE</span><strong>${duration(s.stats.totalDurationSeconds)}</strong></div></div>${s.managed===false?'':`<div class="actions">${s.sourceType==='folder'?`<a class="primary" href="/ui/workspace?tab=register&source=${esc(s.id)}" title="Çalışma alanı › Kayıt sekmesinde bu kaynağı seçer">Kayıt</a><button type="button" class="primary" data-ds="play" data-id="${esc(s.id)}">Dinle</button>`:''}<button type="button" data-ds="edit" data-id="${esc(s.id)}">Düzenle</button><button type="button" data-ds="refresh" data-id="${esc(s.id)}">İstatistikleri yenile</button><button type="button" data-ds="toggle" data-id="${esc(s.id)}" data-enabled="${String(!s.enabled)}">${s.enabled?'Devre dışı bırak':'Etkinleştir'}</button><button type="button" class="danger" data-ds="remove" data-id="${esc(s.id)}">Kaldır</button></div>`}</article>`).join(''):'<div class="panel muted">Henüz veri kaynağı yok.</div>'}
async function load(){try{render((await request('/v1/data-sources')).sources)}catch(e){status(e,true)}}function status(x,bad=false){$('ds-status').className=bad?'bad':'good';$('ds-status').textContent=x}
async function addSource(){try{await request('/v1/data-sources',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:$('name').value,path:$('path').value,sourceType:$('type').value,speakerIdPattern:$('pattern').value.trim()||null,folderLayout:$('type').value==='folder'?$('layout').value:null})});status('Kaynak eklendi ve istatistikleri hesaplandı.');load()}catch(e){status(e.message,true)}}
async function previewSpeakers(pathId='path',patternId='pattern',layoutId=null){const path=$(pathId).value.trim();if(!path){status('Önce bir klasör yolu girin.',true);return}try{const layout=layoutId?$(layoutId).value:'auto';const p=new URLSearchParams({path,pattern:$(patternId).value.trim(),layout});const d=await request('/v1/data-sources/preview-speakers?'+p);if(layoutId&&d.layout&&d.layout!=='auto'){$(layoutId).value=d.layout;onLayoutChange(layoutId,patternId)}if(d.layout==='gsm'){const files=d.phones.reduce((t,x)=>t+x.fileCount,0),valid=d.phones.reduce((t,x)=>t+x.validCount,0);let msg=`Önizleme (GSM): ${d.phones.length} telefon, ${files} kayıt (${valid} geçerli) — `+d.phones.slice(0,4).map(x=>`${x.phone} [sol=${x.leftRole}, sağ=${x.rightRole}]`).join(', ')+(d.phones.length>4?` +${d.phones.length-4}`:'');if(d.warnings.length)msg+=` · ⚠ atlanan/uyarılı: ${d.warnings.slice(0,3).map(esc).join(' | ')}${d.warnings.length>3?'…':''}`;status(msg,false);return}const samples=d.speakers.slice(0,6).map(x=>x.speakerId).join(', ');const more=d.speakers.length>6?` +${d.speakers.length-6} kişi`:'';const ignored=d.ignoredFolders.length?` · atlanan ${d.ignoredFolders.length}: ${esc(d.ignoredFolders.slice(0,3).join(', '))}${d.ignoredFolders.length>3?'…':''}`:'';status(`Önizleme (Düz): ${d.speakers.length} benzersiz konuşmacı, ${d.speakers.reduce((t,x)=>t+x.fileCount,0)} dosya — ${esc(samples)}${more}${ignored}`,false)}catch(e){status(e.message,true)}}
async function choosePath(pathId,typeId){try{const d=await request('/v1/data-sources/select-path',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({sourceType:$(typeId).value,currentPath:$(pathId).value})});if(d.path)$(pathId).value=d.path}catch(e){status(e.message,true)}}
function beginEdit(id){const s=sources.find(x=>x.id===id);if(!s)return;editing=id;$('editName').value=s.name;$('editType').value=s.sourceType;$('editPath').value=s.path;$('editPattern').value=s.speakerIdPattern||'';$('editLayout').value=s.folderLayout&&s.folderLayout!=='auto'?s.folderLayout:'flat';onTypeChange('editType','editLayout');onLayoutChange('editLayout','editPattern');$('editor').classList.remove('hidden');$('editName').focus()}function cancelEdit(){editing=null;$('editor').classList.add('hidden')}async function saveEdit(){if(!editing)return;try{await patchSource(editing,{name:$('editName').value,path:$('editPath').value,sourceType:$('editType').value,speakerIdPattern:$('editPattern').value.trim()||null,folderLayout:$('editType').value==='folder'?$('editLayout').value:null});status('Kaynak yolu ve bilgileri güncellendi.');cancelEdit();load()}catch(e){status(e.message,true)}}
async function patchSource(id,payload){return request(`/v1/data-sources/${id}`,{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)})}async function updateSource(id,payload){try{await patchSource(id,payload);load()}catch(e){status(e.message,true)}}async function removeSource(id){if(!confirm('Kaydı envanterden kaldırmak istiyor musunuz? Dosyalar silinmez.'))return;try{await request(`/v1/data-sources/${id}`,{method:'DELETE'});load()}catch(e){status(e.message,true)}}
function openPlay(id){const s=sources.find(x=>x.id===id);if(!s)return;if(window.sesatlasPlayer)sesatlasPlayer.browse(id,s.name);else status('Ses çalar yüklenemedi.',true)}
const panel=document.getElementById('panel-sources');
panel.addEventListener('click',event=>{
  const button=event.target.closest('[data-ds]');if(!button)return;
  const ds=button.dataset.ds,id=button.dataset.id;
  if(ds==='example')applyExample(Number(button.dataset.index),button.dataset.target);
  else if(ds==='play')openPlay(id);
  else if(ds==='edit')beginEdit(id);
  else if(ds==='refresh')updateSource(id,{refresh:true});
  else if(ds==='toggle')updateSource(id,{enabled:button.dataset.enabled==='true'});
  else if(ds==='remove')removeSource(id);
});
$('type').addEventListener('change',()=>onTypeChange('type','layout'));
$('layout').addEventListener('change',()=>onLayoutChange('layout','pattern'));
$('editType').addEventListener('change',()=>onTypeChange('editType','editLayout'));
$('editLayout').addEventListener('change',()=>onLayoutChange('editLayout','editPattern'));
$('preview').addEventListener('click',()=>previewSpeakers());
$('choose').addEventListener('click',()=>choosePath('path','type'));
$('add').addEventListener('click',addSource);
$('editPreview').addEventListener('click',()=>previewSpeakers('editPath','editPattern','editLayout'));
$('editChoose').addEventListener('click',()=>choosePath('editPath','editType'));
$('editSave').addEventListener('click',saveEdit);
$('editCancel').addEventListener('click',cancelEdit);
$('patternHelpAdd').innerHTML=patternExamplesHtml('pattern');$('patternHelpEdit').innerHTML=patternExamplesHtml('editPattern');load();
window.sesatlasSources={refresh:load};
})();"""

# Scoped stylesheet for the sources panel. The workspace page also loads
# tools.css whose generic ``.sources``/``.source`` grid and radio-card rules
# must not leak into the data-source inventory.
DATA_CSS = r"""
#panel-sources .lead,#panel-sources .muted{color:var(--muted)}
#panel-sources .panel,#panel-sources .source{background:linear-gradient(145deg,#122237,#0c1829);border:1px solid var(--line);border-radius:15px;padding:18px}
#panel-sources .source{position:static;display:block;min-height:0;text-align:left;cursor:default}
#panel-sources .source:hover{transform:none}
#panel-sources .source::before{display:none}
#panel-sources .source span:not(.chip){display:inline;color:inherit;font-size:13px;line-height:1.5}
#panel-sources .form{display:grid;grid-template-columns:1fr 1fr .9fr 2fr 1.4fr auto auto auto;gap:10px;margin:22px 0}
#panel-sources .pattern-help{grid-column:1/-1;font-size:11.5px;color:var(--muted);margin-top:-2px}
#panel-sources .pattern-examples{display:grid;gap:5px;margin:7px 0}
#panel-sources .pex{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
#panel-sources .pex code{background:#06101c;border:1px solid var(--line);border-radius:6px;padding:2px 7px;color:#aee0ff;font-size:11px}
#panel-sources .pex button{padding:3px 10px;font-size:11px}
#panel-sources .chip{background:#0d1728;border:1px solid var(--line);border-radius:999px;padding:3px 9px;font-size:11px;color:#c7d7e9}
#panel-sources .edit-form{margin-top:12px;grid-template-columns:1fr 1fr .9fr 2fr 1.4fr auto auto auto auto}
#panel-sources input,#panel-sources select,#panel-sources button{border:1px solid var(--line);border-radius:9px;background:#091625;color:var(--text);padding:11px}
#panel-sources button{cursor:pointer;font-weight:700}
#panel-sources .primary{background:#087db4}
#panel-sources .actions a.primary{display:inline-flex;align-items:center;padding:11px 16px;color:#fff;text-decoration:none;font-weight:700}
#panel-sources .sources{display:grid;grid-template-columns:1fr;gap:12px;padding:0}
#panel-sources .source-head{display:flex;justify-content:space-between;gap:15px}
#panel-sources .stats{display:grid;grid-template-columns:repeat(4,1fr);gap:9px;margin-top:14px}
#panel-sources .stat{padding:11px;background:#091625;border-radius:9px}
#panel-sources .stat span,#panel-sources .stat strong{display:block}
#panel-sources .stat span{font-size:10px;color:var(--muted)}
#panel-sources .actions{display:flex;gap:7px;margin-top:13px;flex-wrap:wrap}
#panel-sources .editor-actions{display:flex;gap:var(--space-2);margin-top:0}
#panel-sources .pattern-chip{margin-top:var(--space-2)}
#panel-sources .danger{color:#ff9ca8}
#ds-status{min-height:24px}
#panel-sources .bad{color:var(--bad)}
#panel-sources .good{color:var(--good)}
#panel-sources .hidden{display:none}
@media(max-width:900px){#panel-sources .form,#panel-sources .stats{grid-template-columns:1fr 1fr}}
@media(max-width:520px){#panel-sources .form,#panel-sources .stats{grid-template-columns:1fr}}
"""
