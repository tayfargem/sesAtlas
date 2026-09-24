# ruff: noqa: E501
"""Library catalog and coherence panels for the workspace "Katalog/Bütünlük" tabs.

The workspace page (``ui/workspace.py``) composes the shared registration
widget (``enrollment.py``), the verbatim speaker catalog (moved here from the
old ``speakers.py`` page) and a coherence health panel backed by
``GET /v1/coherence``. Tabs are plain HTML panels toggled by the workspace
script; deep links use ``?tab=`` (default ``register``) and ``?source=<id>`` to
pre-select a data source in the registration widget.
"""

from speaker_recognition.ui.base import LIBRARY_CSS

# Catalog content moved from the old speakers page; its script is an IIFE that
# exposes ``window.sesatlasCatalog`` and drives the panel through delegated
# ``data-action`` handlers (same pattern as the coherence panel).
_CATALOG_HTML = """<h2>Konuşmacı Kataloğu</h2><p class="lead">Kayıtlı konuşmacıları arayın, sıralayın, toplu silin/geri açın, birleştirin veya referanslarını yönetin. Kimlik benzersizdir; görünen adlar aynı olabilir. Silme ve birleştirme sonrası arama indeksi anında yenilenir.</p>
<div class="toolbar">
  <input id="search" type="search" placeholder="Ara (kimlik veya görünen ad)" data-action="search">
  <select id="statusFilter" data-action="filter-status">
    <option value="active">Aktif</option>
    <option value="deleted">Silinenler</option>
    <option value="all">Tümü</option>
  </select>
  <button data-action="load">Yenile</button>
  <button data-action="export-csv">CSV indir</button>
  <button data-action="toggle-merge">Birleştir…</button>
  <button data-action="toggle-duplicates">Yinelenenleri bul…</button>
  <span id="count" class="muted"></span>
</div>
<div id="bulkbar">
  <span id="bulkInfo"></span>
  <button class="danger" data-action="bulk-delete">Seçilenleri sil</button>
  <button class="primary" data-action="bulk-restore">Seçilenleri geri aç</button>
  <button data-action="clear-selection">Seçimi bırak</button>
</div>
<div id="mergePanel">
  <div style="display:flex;gap:14px;align-items:end;flex-wrap:wrap">
    <div class="field"><span>Kaynak (yutulacak kişi)</span><select id="mergeSource"></select></div>
    <div class="field"><span>Hedef (kalacak kişi)</span><select id="mergeTarget" data-action="merge-target"></select></div>
    <button class="primary" data-action="submit-merge">Birleştir</button>
    <button data-action="cancel-merge">Vazgeç</button>
  </div>
  <div class="footnote">Birleştirmede kaynak kişinin tüm referansları hedef kişiye taşınır, hedefin merkez vektörleri etkilenen modeller için yeniden hesaplanır ve kaynak kimliği katalogdan kaldırılır.</div>
</div>
<div id="dupPanel">
  <div class="duphead"><strong>Yinelenen kişiler</strong><span class="muted" id="dupMeta"></span></div>
  <div id="dupBody" class="muted">Yükleniyor…</div>
</div>
<div class="panel" style="padding:6px 12px">
  <div style="overflow-x:auto">
    <table>
      <thead>
        <tr>
          <th style="width:34px"><input type="checkbox" id="selAll" data-action="select-all"></th>
          <th class="sortable" data-key="externalId" data-action="sort">Kimlik <span id="s-externalId"></span></th>
          <th class="sortable" data-key="displayName" data-action="sort">Görünen ad <span id="s-displayName"></span></th>
          <th>Modeller</th>
          <th class="sortable num" data-key="profileCount" data-action="sort">Profil <span id="s-profileCount"></span></th>
          <th>Durum</th>
          <th class="sortable" data-key="updatedAt" data-action="sort">Güncellenme <span id="s-updatedAt"></span></th>
          <th>İşlemler</th>
        </tr>
      </thead>
      <tbody id="rows"></tbody>
    </table>
  </div>
  <div id="moreRow" class="more"></div>
  <div class="footnote">Model rozetleri, konuşmacı imzasının hangi embedding modeliyle çıkarıldığını gösterir (üzerine gelinince yaklaşım ve boyut görünür). Yeni kayıtlarda kimlik otomatik üretilir; görünen ad serbestçe tekrarlanabilir.</div>
</div>
<div id="warnings" class="issue warn" style="display:none"></div>
<div id="status"></div>"""

_CATALOG_JS = r"""(()=>{
const $=id=>document.getElementById(id);
const esc=v=>String(v??'').replace(/[&<>'"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;',"'":'&#39;','"':'&quot;'}[c]));
const attr=v=>String(v).replace(/[^A-Za-z0-9_-]/g,'');
const host=document.getElementById('panel-catalog');
let speakers=[],openRefs={},modelsInfo={},selected=new Set(),renaming=null,sortKey='externalId',sortDir=1,pageLimit=200;
const PAGE_SIZE=200;
async function request(url,options){const r=await fetch(url,options);if(r.status===204)return null;const d=await r.json().catch(()=>null);if(!r.ok){const detail=d&&(typeof d.detail==='string'?d.detail:JSON.stringify(d.detail));throw new Error(detail||('HTTP '+r.status))}return d}
function status(x,bad=false){const e=$('status');e.className=bad?'bad':'good';e.textContent=x}
function onSearch(){pageLimit=PAGE_SIZE;render()}
function sortBy(key){if(sortKey===key)sortDir=-sortDir;else{sortKey=key;sortDir=1}render()}
async function load(){try{const [data,info,configStatus]=await Promise.all([request('/v1/speakers?includeInactive=true'),request('/v1/embedding-models').catch(()=>null),request('/v1/speakers/config-status').catch(()=>null)]);speakers=data.speakers||[];(info&&info.models||[]).forEach(m=>{modelsInfo[m.key]=m});selected.clear();openRefs={};renaming=null;render();if(configStatus&&configStatus.mismatchedSpeakerCount>0){$('warnings').style.display='block';$('warnings').innerHTML=`<b>⚠ ${configStatus.mismatchedSpeakerCount} konuşmacı yapılandırma uyumsuzluğu</b><br>Mevcut ayarlarla kaydedilmemiş konuşmacılar var. Kimlik tanıma doğruluğu etkilenebilir. Bu konuşmacıları yeniden kaydetmeyi düşünün.`}else{$('warnings').style.display='none'}}catch(e){status(e.message,true)}}
function filteredSpeakers(){const term=$('search').value.trim().toLowerCase(),st=$('statusFilter').value,key=sortKey;const list=speakers.filter(s=>(st==='all'||(st==='deleted'?!s.active:s.active))&&(!term||(s.externalId+' '+(s.displayName||'')).toLowerCase().includes(term)));const val=s=>key==='displayName'?(s.displayName||''):key==='externalId'?s.externalId.toLowerCase():Number(s[key]||0);return list.slice().sort((a,b)=>{const va=val(a),vb=val(b);return (va<vb?-1:va>vb?1:0)*sortDir})}
function render(){const list=filteredSpeakers(),shown=list.slice(0,pageLimit);
['externalId','displayName','profileCount','updatedAt'].forEach(k=>{$('s-'+k).textContent=k===sortKey?(sortDir>0?'▲':'▼'):''});
$('count').textContent=`${list.length}/${speakers.length} kişi`;
$('rows').innerHTML=shown.length?shown.map(s=>{
const deleted=!s.active,id=s.externalId;
const badges=(s.models||[]).map(m=>`<span class="chip" title="${esc((modelsInfo[m.modelKey]?.approach)||m.modelKey)}${m.dimension?' · '+m.dimension+' boyut':''}\nReferans: ${m.referenceCount}">${esc(modelsInfo[m.modelKey]?.label||m.modelKey)}</span>`).join('')||'<span class="muted">—</span>';
const configWarn=s.configMismatch?`<span class="badge warn" title="Yapılandırma uyumsuzluğu: Bu konuşmacı farklı ayarlarla kaydedilmiş">⚠</span>`:'';
const checked=selected.has(id);
return `<tr class="${deleted?'deleted':''}" data-id="${esc(id)}">
<td><input type="checkbox" ${checked?'checked':''} data-action="toggle-sel" data-id="${esc(id)}"></td>
<td><strong>${esc(id)}</strong> <button class="iconbtn" title="Kimliği kopyala" data-action="copy-id" data-id="${esc(id)}">⧉</button></td>
<td>${renaming===id?`<span class="renamebox"><input id="rnInput" value="${esc(s.displayName??'')}" placeholder="Görünen ad"><button class="primary" data-action="submit-rename" data-id="${esc(id)}">✓</button><button data-action="cancel-rename">✕</button></span>`:`<span>${esc(s.displayName||'—')}</span> <button class="iconbtn" title="Yeniden adlandır" ${deleted?'disabled':''} data-action="start-rename" data-id="${esc(id)}">✎</button>`}</td>
<td>${badges}${configWarn}</td>
<td class="num">${s.profileCount??0}</td>
<td><span class="badge ${deleted?'off':'on'}">${deleted?'Silinmiş':'Aktif'}</span></td>
<td class="muted">${new Date(s.updatedAt).toLocaleString('tr-TR')}</td>
<td><div class="rowbtns">
${!deleted?`<button data-action="toggle-refs" data-id="${esc(id)}">Referanslar ▾</button>`:''}
${deleted?`<button class="primary" data-action="restore-one" data-id="${esc(id)}">Geri aç</button>`:`<button class="danger" data-action="remove-one" data-id="${esc(id)}">Sil</button>`}
</div></td></tr>
${openRefs[id]?`<tr><td colspan="8"><details class="ref" open><summary>Referanslar · ${esc(id)}</summary><div class="refswrap" id="refs-${attr(id)}">Yükleniyor…</div></details></td></tr>`:''}`
}).join(''):'<tr><td colspan="8" class="muted">Kayıt bulunamadı.</td></tr>';
$('moreRow').innerHTML=list.length>shown.length?`<button data-action="load-more">Daha fazla göster (${list.length-shown.length} kayıt)</button>`:'';
updateBulkbar(list)}
function updateBulkbar(visible){const all=document.querySelectorAll('tr[data-id] input[type=checkbox]');const selAll=$('selAll');const visibleChecked=[...all].filter(x=>x.checked);selAll.indeterminate=visibleChecked.length>0&&visibleChecked.length<all.length;selAll.checked=all.length>0&&visibleChecked.length===all.length;
const n=selected.size;$('bulkbar').classList.toggle('show',n>0);if(n>0)$('bulkInfo').textContent=`${n} kişi seçildi`}
function toggleSel(id,on){on?selected.add(id):selected.delete(id);updateBulkbar()}
function toggleAll(box){document.querySelectorAll('tr[data-id]').forEach(tr=>{const id=tr.dataset.id;if(!id)return;const cb=tr.querySelector('input[type=checkbox]');if(cb)cb.checked=box.checked;box.checked?selected.add(id):selected.delete(id)});updateBulkbar()}
function clearSelection(){selected.clear();render()}
async function copyId(id){try{await navigator.clipboard.writeText(id);status(`${id} panoya kopyalandı.`)}catch(e){status('Kopyalanamadı: '+id,true)}}
// Re-rendering the table drops focus to <body>; restore it to the control the
// user came from so keyboard flow survives rename/merge round-trips.
function focusAction(action,id){const selector=id?`[data-action="${action}"][data-id="${attr(id)}"]`:`[data-action="${action}"]`;const node=document.querySelector(selector);if(node&&!node.disabled)node.focus()}
function startRename(id){renaming=id;render();const inp=$('rnInput');if(inp){inp.focus();inp.select();inp.onkeydown=e=>{if(e.key==='Enter')submitRename(inp.closest('tr').dataset.id);else if(e.key==='Escape')cancelRename()}}}
function cancelRename(){const id=renaming;renaming=null;render();focusAction('start-rename',id)}
async function submitRename(id){const value=$('rnInput').value.trim();try{await request(`/v1/speakers/${encodeURIComponent(id)}`,{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify({displayName:value})});renaming=null;status(`Görünen ad güncellendi: ${id}`);await load();focusAction('start-rename',id)}catch(e){status(e.message,true)}}
async function bulkAction(action){const ids=[...selected];if(!ids.length)return;const verb=action==='delete'?'silinsin':'geri açılsın';if(!confirm(`${ids.length} kişi ${verb} mi?\n\n${action==='delete'?'Silme geri alınabilir ("Tümü" filtresi ile).':'Arama indeksi yenilenecek.'}`))return;try{const d=await request('/v1/speakers/bulk',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action,speakerIds:ids})});status(`${d.changed.length} kişi işlendi${d.unchanged.length?` (${d.unchanged.length} zaten istenen durumda)`:''}.`);await load()}catch(e){status(e.message,true)}}
function mergeOptions(exclude){const active=speakers.filter(s=>s.active);return active.filter(s=>s.externalId!==exclude).map(s=>`<option value="${esc(s.externalId)}">${esc(s.displayName?s.displayName+' · ':'')}${esc(s.externalId)}</option>`).join('')}
function fillMergeSelects(){$('mergeTarget').innerHTML=mergeOptions(null);$('mergeSource').innerHTML=mergeOptions($('mergeTarget').value)}
function toggleMerge(force){const panel=$('mergePanel'),show=typeof force==='boolean'?force:!panel.classList.contains('show');panel.classList.toggle('show',show);if(show){fillMergeSelects();$('mergeSource').focus()}else focusAction('toggle-merge')}
async function submitMerge(){const source=$('mergeSource').value,target=$('mergeTarget').value;if(!source||!target){status('Kaynak ve hedef seçilmelidir.',true);return}if(source===target){status('Kaynak ve hedef farklı olmalıdır.',true);return}if(!confirm(`"${source}" kişisi "${target}" içine birleştirilsin mi?\n\nReferanslar taşınır, merkez vektörler yeniden hesaplanır ve "${source}" kimliği katalogdan kaldırılır.`))return;try{const d=await request('/v1/speakers/merge',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({sourceId:source,targetId:target})});status(`Birleştirildi: ${d.summary.movedReferenceCount} referans taşındı, ${d.summary.droppedDuplicateCount} yinelenen atıldı.`);toggleMerge(false);await load()}catch(e){status(e.message,true)}}
async function removeOne(id){if(!confirm(`"${id}" silinsin mi?\n\nKayıt kalıcı olarak silinmez; "Silinenler" filtresi ile geri açabilirsiniz.`))return;try{await request(`/v1/speakers/${encodeURIComponent(id)}`,{method:'DELETE'});selected.delete(id);status(`${id} silindi (geri açılabilir).`);await load()}catch(e){status(e.message,true)}}
async function restoreOne(id){try{await request(`/v1/speakers/${encodeURIComponent(id)}/restore`,{method:'POST'});status(`${id} geri açıldı.`);await load()}catch(e){status(e.message,true)}}
async function exportCsv(){const list=filteredSpeakers();if(!list.length){status('Dışa aktarılacak kayıt yok.',true);return}const head=['Kimlik','Gorunen ad','Durum','Profil sayisi','Modeller','Olusturma','Guncellenme'];const escCell=v=>`"${String(v??'').replaceAll('"','""')}"`;const lines=[head.join(',')].concat(list.map(s=>[s.externalId,s.displayName||'',s.active?'aktif':'silinmis',s.profileCount??0,(s.models||[]).map(m=>`${m.modelKey}(r:${m.referenceCount})`).join(' | '),s.createdAt||'',s.updatedAt||''].map(escCell).join(',')));const blob=new Blob(['\ufeff'+lines.join('\r\n')],{type:'text/csv;charset=utf-8'});const a=document.createElement('a');a.href=URL.createObjectURL(blob);const ts=new Date().toISOString().slice(0,19).replace(/[:T]/g,'-');a.download=`konusmacilar-${ts}.csv`;a.click();URL.revokeObjectURL(a.href);status(`${list.length} kayıt CSV olarak indirildi.`)}
async function toggleRefs(id){if(openRefs[id]){delete openRefs[id];render();return}openRefs[id]=true;render();await fillRefs(id)}
async function fillRefs(id){const box=$('refs-'+attr(id));if(!box)return;try{const refs=(await request(`/v1/speakers/${encodeURIComponent(id)}/references`)).references;box.innerHTML=refs.length?`<table><thead><tr><th>#</th><th>Kaynak</th><th>Model</th><th>Süre</th><th>Kalite</th><th>Durum</th><th></th></tr></thead><tbody>${refs.map(r=>`<tr><td>${r.id}</td><td title="${esc(r.sourceName||'')}">${esc((r.sourceName||'').split(/[\\/]/).pop()||'—')}${r.recordingId?` <span class="muted">(${esc(r.recordingId)})</span>`:''}</td><td><span class="chip" title="${esc((modelsInfo[r.modelKey]||{}).approach||'')}">${esc((modelsInfo[r.modelKey]||{}).label||r.modelKey)}</span></td><td class="num">${Number(r.speechDurationSeconds||0).toFixed(1)} sn</td><td class="num">${Number(r.qualityScore||0).toFixed(2)}</td><td><span class="badge ${r.active?'on':'off'}">${r.active?'aktif':'pasif'}</span></td><td><button class="danger" data-action="remove-ref" data-id="${esc(id)}" data-ref="${r.id}">Sil</button></td></tr>`).join('')}</tbody></table>`:'<div class="muted">Bu model için kayıtlı referans yok.</div>'}catch(e){box.textContent=e.message}}
async function removeRef(id,referenceId){if(!confirm(`Referans #${referenceId} silinsin mi? Aktif referans seti ve centroid yeniden hesaplanacak.`))return;try{const d=await request(`/v1/speakers/${encodeURIComponent(id)}/references/${referenceId}`,{method:'DELETE'});status(`Referans silindi; aktif referans sayısı: ${d.referenceCount}`);await load();if(openRefs[id])await fillRefs(id)}catch(e){status(e.message,true)}}
let dupOpen=false,dupData=null;
async function toggleDuplicates(){dupOpen=!dupOpen;$('dupPanel').classList.toggle('show',dupOpen);if(dupOpen)await loadDuplicates()}
async function loadDuplicates(){try{const d=await request('/v1/speakers/duplicates');dupData=d;renderDuplicates()}catch(e){$('dupBody').textContent='';status(e.message,true)}}
function renderDuplicates(){const d=dupData,meta=$('dupMeta'),body=$('dupBody');if(!d){meta.textContent='';body.innerHTML='<div class="muted">Sonuç yok.</div>';return}const pct=v=>`${(v*100).toFixed(1)}%`;
if(!d.enabled){meta.textContent='';body.innerHTML='<div class="muted">Kopya tespiti kapalı: <code>speaker_management.dedup_enabled</code> veya <code>search.enabled</code> etkinleştirilmeli.</div>';return}
const mergedCount=d.autoMergeCandidates.reduce((n,c)=>n+c.memberIds.length-1,0);
meta.innerHTML=`${d.catalogSize} aktif kişi · ${d.autoMergeCandidates.length} grup (${mergedCount} otomatik birleştirme) · ${d.suggestions.length} öneri · eşik ≥${pct(d.duplicateThreshold)} · ${esc(d.metric)}`;
if(!d.autoMergeCandidates.length&&!d.suggestions.length){body.innerHTML='<div class="muted">Benzer konuşmacı bulunamadı.</div>';return}
body.innerHTML='';
if(d.autoMergeCandidates.length){const sec=document.createElement('div');sec.className='dupsec';sec.innerHTML=`<div class="dupsechead"><strong>Otomatik birleştirme (≥${pct(d.duplicateThreshold)})</strong><button class="primary" data-action="dup-auto-all">Tüm grupları birleştir (${d.autoMergeCandidates.length})</button></div>`;body.appendChild(sec);d.autoMergeCandidates.forEach(c=>{const card=document.createElement('div');card.className='dupcard';card.innerHTML=`<div class="dupcardhead"><span><b class="good">${esc(c.canonicalId)}</b> ← ${c.memberIds.filter(id=>id!==c.canonicalId).map(esc).join(', ')}</span><button class="primary" data-action="dup-auto-cluster" data-id="${esc(c.canonicalId)}">Grubu birleştir</button></div><div class="footnote">Benzerlik: ${c.scores.map(s=>`${esc(s.sourceId)}↔${esc(s.targetId)} <b>${pct(s.score)}</b>`).join(' · ')}<br>Referanslar: ${c.memberIds.map(id=>`${esc(id)}:${c.referenceCounts[id]??0}`).join(' · ')}</div>`;body.appendChild(card)})}
if(d.suggestions.length){const sec=document.createElement('div');sec.className='dupsec';sec.innerHTML=`<div class="dupsechead"><strong>Manuel birleştirme önerileri (${pct(d.suggestionThreshold)}–${pct(d.duplicateThreshold)})</strong></div>`;body.appendChild(sec);const t=document.createElement('table');t.innerHTML=`<thead><tr><th>Benzerlik</th><th>Kaynak</th><th>Hedef</th><th></th></tr></thead><tbody>${d.suggestions.map(s=>`<tr><td class="num">${pct(s.score)}</td><td>${esc(s.sourceId)}</td><td>${esc(s.targetId)}</td><td><button class="primary" data-action="dup-merge" data-source="${esc(s.sourceId)}" data-target="${esc(s.targetId)}">Birleştir</button></td></tr>`).join('')}</tbody>`;sec.appendChild(t)}
}
async function autoMergeCluster(canonicalId){const n=dupData.autoMergeCandidates.find(c=>c.canonicalId===canonicalId);if(!n)return;const ids=n.memberIds.filter(id=>id!==canonicalId);if(!confirm(`"${canonicalId}" grubu birleştirilsin mi?\n\n${ids.join(', ')} → ${canonicalId} (${ids.length} kimlik yutulur, referanslar taşınır).`))return;await doAutoMerge({canonicalIds:[canonicalId]})}
async function autoMergeAll(){const all=dupData.autoMergeCandidates;const total=all.reduce((n,c)=>n+c.memberIds.length-1,0);if(!all.length){status('Birleştirilecek grup yok.',true);return}if(!confirm(`${all.length} grup birleştirilsin mi?\n\nHedef kimlikler kalır; ${total} kimlik yutulur, referanslar taşınır ve arama indeksi yenilenir.`))return;await doAutoMerge({})}
async function doAutoMerge(body){try{const d=await request('/v1/speakers/duplicates/auto-merge',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});if(d.status==='NO_DUPLICATES')status('Birleştirilecek grup yok.');else status(`${d.clusterCount} grup birleştirildi; ${d.movedReferenceCount} referans taşındı.`);await load();await loadDuplicates()}catch(e){status(e.message,true)}}
async function mergeSuggestion(source,target){if(!confirm(`Öneri birleştirilsin mi?\n\n"${source}" → "${target}" (referanslar taşınır, kaynak kaldırılır).`))return;try{const d=await request('/v1/speakers/merge',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({sourceId:source,targetId:target})});status(`Birleştirildi: ${d.summary.movedReferenceCount} referans taşındı, ${d.summary.droppedDuplicateCount} yinelenen atıldı.`);await load();await loadDuplicates()}catch(e){status(e.message,true)}}
host.addEventListener('click',async event=>{
  const el=event.target.closest('[data-action]');if(!el)return;
  const action=el.dataset.action,id=el.dataset.id;
  if(action==='load'){await load();return}
  if(action==='export-csv'){await exportCsv();return}
  if(action==='toggle-merge'){toggleMerge();return}
  if(action==='toggle-duplicates'){await toggleDuplicates();return}
  if(action==='bulk-delete'){await bulkAction('delete');return}
  if(action==='bulk-restore'){await bulkAction('restore');return}
  if(action==='clear-selection'){clearSelection();return}
  if(action==='submit-merge'){await submitMerge();return}
  if(action==='cancel-merge'){toggleMerge(false);return}
  if(action==='copy-id'){await copyId(id);return}
  if(action==='start-rename'){startRename(id);return}
  if(action==='submit-rename'){await submitRename(id);return}
  if(action==='cancel-rename'){cancelRename();return}
  if(action==='toggle-refs'){await toggleRefs(id);return}
  if(action==='restore-one'){await restoreOne(id);return}
  if(action==='remove-one'){await removeOne(id);return}
  if(action==='remove-ref'){await removeRef(id,Number(el.dataset.ref));return}
  if(action==='load-more'){pageLimit+=PAGE_SIZE;render();return}
  if(action==='dup-auto-all'){await autoMergeAll();return}
  if(action==='dup-auto-cluster'){await autoMergeCluster(id);return}
  if(action==='dup-merge'){await mergeSuggestion(el.dataset.source,el.dataset.target);return}
  if(action==='sort'){sortBy(el.dataset.key);return}
});
host.addEventListener('change',event=>{
  const el=event.target;if(!el.matches)return;
  if(el.matches('[data-action="select-all"]')){toggleAll(el);return}
  if(el.matches('[data-action="toggle-sel"]')){toggleSel(el.dataset.id,el.checked);return}
  if(el.matches('[data-action="filter-status"]')){render();return}
  if(el.matches('[data-action="merge-target"]')){fillMergeSelects();return}
});
host.addEventListener('input',event=>{
  const el=event.target;if(el&&el.matches&&el.matches('[data-action="search"]'))onSearch();
});
load();
window.sesatlasCatalog={load,render,onSearch,sortBy,toggleMerge,toggleDuplicates,exportCsv,refresh:load};
})();
"""

_COH_HTML = """<div class="coh-toolbar">
  <h2 style="margin:0">Bütünlük</h2>
  <button id="coh-rerun" class="primary" type="button">Raporu yenile</button>
  <span id="coh-status" class="coh-status coh-ok">Bütünlük raporu bekleniyor…</span>
</div>
<div id="coh-meta" class="coh-meta"></div>
<div id="coh-issues"></div>
<div id="coh-checks"></div>"""


# Coherence panel script. This IIFE exposes ``window.sesatlasCoh`` and uses the
# same delegated/debounced pattern as the catalog. Three builders still emit
# inline ``onclick=`` strings (reEnrollButton, the renderIssue merge action and
# the dupcard/mergeAll/mergePair buttons) because they interpolate escaped ids
# and would need a delegated data-action rewrite plus a CSP pass together; that
# rewrite is deferred, not forgotten.
_COH_JS = r"""(()=>{
const $=id=>document.getElementById(id);
const esc=v=>String(v??'').replace(/[&<>'"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;',"'":'&#39;','"':'&quot;'}[c]));
const q=v=>esc(String(v??'').replace(/\\/g,'\\\\').replace(/'/g,"\\'"));
const pct=v=>`${(Number(v)*100).toFixed(1)}%`;
async function request(url,options){const r=await fetch(url,options);if(r.status===204)return null;const d=await r.json().catch(()=>null);if(!r.ok){const detail=d&&(typeof d.detail==='string'?d.detail:JSON.stringify(d.detail));throw new Error(detail||('HTTP '+r.status))}return d}
let report=null;
const issueNames={CONFIG_MISMATCH:'Yapılandırma uyumsuzluğu',DUPLICATE_CLUSTER:'Yinelenen kişi grubu',DUPLICATE_SUGGESTION:'Olası yinelenen çift',THIN_SPEAKER:'İnce kayıt'};
function chips(ids,limit=40){const list=ids||[];return list.length?`<div class="coh-chips">${list.slice(0,limit).map(id=>`<span class="chip">${esc(id)}</span>`).join('')}${list.length>limit?`<span class="chip muted">+${list.length-limit}</span>`:''}</div>`:''}
function setStatus(text,bad=false){const e=$('coh-status');e.className='coh-status '+(bad?'coh-issues':'coh-ok');e.textContent=text}
async function refresh(){
  setStatus('Yükleniyor…');$('coh-meta').textContent='Bütünlük raporu hazırlanıyor…';$('coh-issues').innerHTML='';$('coh-checks').innerHTML='';
  try{report=await request('/v1/coherence');render()}catch(e){setStatus(e.message,true);$('coh-meta').textContent=''}
}
function reEnrollButton(){return `<button class="primary" type="button" onclick="window.sesatlasWorkspace&&window.sesatlasWorkspace.switchTab('register')">Yeniden kaydet</button>`}
function renderIssue(issue){
  const label=issueNames[issue.kind]||issue.kind;
  const action=issue.action==='merge'?`<button type="button" onclick="document.querySelector('#coh-dup,#coh-dup-disabled')&&document.querySelector('#coh-dup,#coh-dup-disabled').scrollIntoView({behavior:'smooth'})">Yinelenenler bölümü</button>`:(issue.action==='re-enroll'?reEnrollButton():'');
  return `<div class="issue ${issue.severity==='warn'?'warn':'info'}"><b>${esc(label)}</b> · ${esc(issue.detail)}<div style="display:flex;gap:8px;flex-wrap:wrap;margin-top:8px;align-items:center">${action}</div>${chips(issue.speakerIds,24)}</div>`;
}
function render(){
  const r=report||{};
  setStatus(r.status==='OK'?'Bütünlük tamam':`Uyarılar var (${(r.issues||[]).length})`,r.status!=='OK');
  $('coh-meta').innerHTML=`Model: <b>${esc(r.modelKey||'—')}</b> · Katalog: ${r.catalogSize??0} kişi · ${new Date().toLocaleTimeString('tr-TR')}`;
  const issues=r.issues||[];
  $('coh-issues').innerHTML=issues.length?`<section class="card coh-section"><div class="card-head"><h2>Bulunan sorunlar</h2><div class="hint">Rapor, katalog ve yapılandırma arasındaki tek ortak sağlık görünümüdür.</div></div><div style="margin-top:14px">${issues.map(renderIssue).join('')}</div></section>`:'';
  $('coh-checks').innerHTML=renderChecks(r.checks||{});
}
function sectionConfig(c){
  return `<section class="card coh-section"><div class="card-head"><h2>Yapılandırma uyumu</h2><div class="hint">Embeddingi etkileyen ayarlar kayıt anındaki parmak iziyle karşılaştırılır.</div></div><div class="metric"><span>Geçerli parmak izi</span><strong>${esc(c.currentFingerprint||'—')}</strong></div><div class="metric"><span>Uyumsuz konuşmacı</span><strong>${c.count??0}</strong></div>${c.count?chips(c.speakerIds)+`<div class="coh-actions">${reEnrollButton()}</div>`:''}</section>`;
}
function sectionDuplicates(d){
  if(!d.enabled)return `<section class="card coh-section" id="coh-dup-disabled"><div class="card-head"><h2>Yinelenen kişiler</h2><div class="hint">Kopya tespiti kapalı: <code>speaker_management.dedup_enabled</code> veya <code>search.enabled</code> etkinleştirilmeli (Ayarlar ekranı).</div></div></section>`;
  const clusters=d.autoMergeCandidates||[],sugg=d.suggestions||[];
  const mergedCount=clusters.reduce((n,c)=>n+(c.memberIds?.length||1)-1,0);
  const head=`<div class="card-head"><h2>Yinelenen kişiler</h2><div class="hint">${d.catalogSize??0} aktif kişi · eşik ≥${pct(d.duplicateThreshold)} · öneri ${pct(d.suggestionThreshold)}–${pct(d.duplicateThreshold)} · ${esc(d.metric||'')}</div></div>`;
  const clusterHtml=clusters.map(c=>{
    const members=c.memberIds||[],others=members.filter(id=>id!==c.canonicalId);
    const scoreLine=(c.scores||[]).map(s=>`${esc(s.sourceId)}↔${esc(s.targetId)} <b>${pct(s.score)}</b>`).join(' · ');
    const refLine=members.map(id=>`${esc(id)}:${c.referenceCounts?.[id]??0}`).join(' · ');
    return `<div class="dupcard"><div class="dupcardhead"><span><b class="good">${esc(c.canonicalId)}</b> ← ${others.map(esc).join(', ')}</span><button class="primary" type="button" onclick="sesatlasCoh.mergeCluster('${q(c.canonicalId)}')">Grubu birleştir</button></div>${scoreLine?`<div class="footnote">Benzerlik: ${scoreLine}</div>`:''}${refLine?`<div class="footnote">Referanslar: ${refLine}</div>`:''}</div>`;
  }).join('');
  const allButton=clusters.length?`<div class="coh-actions"><button class="primary" type="button" onclick="sesatlasCoh.mergeAll()">Tüm grupları birleştir (${clusters.length})</button></div>`:'';
  const suggHtml=sugg.map(s=>`<tr><td class="num">${pct(s.score)}</td><td>${esc(s.sourceId)}</td><td>${esc(s.targetId)}</td><td><button class="primary" type="button" onclick="sesatlasCoh.mergePair('${q(s.sourceId)}','${q(s.targetId)}')">Birleştir</button></td></tr>`).join('');
  const suggSec=sugg.length?`<div class="dupsec"><div class="dupsechead"><strong>Manuel birleştirme önerileri</strong></div><table><thead><tr><th>Benzerlik</th><th>Kaynak</th><th>Hedef</th><th></th></tr></thead><tbody>${suggHtml}</tbody></table></div>`:'';
  return `<section class="card coh-section" id="coh-dup">${head}<div style="margin-top:14px">${clusterHtml}${allButton}${suggSec}</div>${mergedCount?`<div class="footnote">Toplam ${mergedCount} kimlik otomatik birleştirmeye aday.</div>`:''}</section>`;
}
function sectionThin(t){
  return `<section class="card coh-section"><div class="card-head"><h2>İnce kayıtlar</h2><div class="hint">${t.minReferences??2}'den az aktif referans; daha fazla kayıt isabeti artırabilir. Yeniden kayıt bu bölümden yapılabilir.</div></div><div class="metric"><span>Konuşmacı</span><strong>${t.count??0}</strong></div>${chips((t.speakers||[]).map(s=>`${s.displayName?esc(s.displayName)+' · ':''}${esc(s.speakerId)} (${s.referenceCount??0})`))}${(t.count||0)?`<div class="coh-actions">${reEnrollButton()}</div>`:''}</section>`;
}
function sectionCoverage(c){
  const rows=Object.entries(c.perModelSpeakerCounts||{}).sort();
  const missing=c.missingModelKeys||[];
  const missingHtml=missing.length?`<div class="metric"><span>Eksik model</span><strong>${esc(missing.join(', '))}</strong></div>`:'';
  return `<section class="card coh-section"><div class="card-head"><h2>Model kapsamı</h2><div class="hint">Kayıtların hangi embedding modellerinde imzası var.</div></div>${rows.map(([k,v])=>`<div class="metric"><span>${esc(k)}</span><strong>${v}</strong></div>`).join('')}${missingHtml}</section>`;
}
function renderChecks(checks){const parts=[];if(checks.config)parts.push(sectionConfig(checks.config));if(checks.duplicates)parts.push(sectionDuplicates(checks.duplicates));if(checks.thinSpeakers)parts.push(sectionThin(checks.thinSpeakers));if(checks.coverage)parts.push(sectionCoverage(checks.coverage));return parts.join('')}
async function doAutoMerge(body){try{const d=await request('/v1/speakers/duplicates/auto-merge',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});setStatus(d.status==='NO_DUPLICATES'?'Birleştirilecek grup yok.':`${d.clusterCount||0} grup birleştirildi · ${d.movedReferenceCount||0} referans taşındı.`);await refresh();if(window.sesatlasWorkspace&&window.sesatlasWorkspace.refreshCatalog)window.sesatlasWorkspace.refreshCatalog();}catch(e){setStatus(e.message,true)}}
function mergeCluster(canonicalId){const list=(report&&report.checks&&report.checks.duplicates&&report.checks.duplicates.autoMergeCandidates)||[];const c=list.find(x=>x.canonicalId===canonicalId);if(!c)return;const ids=(c.memberIds||[]).filter(id=>id!==canonicalId);if(!confirm(`"${canonicalId}" grubu birleştirilsin mi?\n\n${ids.join(', ')} → ${canonicalId} (${ids.length} kimlik yutulur, referanslar taşınır).`))return;doAutoMerge({canonicalIds:[canonicalId]})}
function mergeAll(){const list=(report&&report.checks&&report.checks.duplicates&&report.checks.duplicates.autoMergeCandidates)||[];if(!list.length){setStatus('Birleştirilecek grup yok.',true);return}if(!confirm(`${list.length} grup birleştirilsin mi? Referanslar taşınır ve arama indeksi yenilenir.`))return;doAutoMerge({})}
async function mergePair(source,target){if(!confirm(`"${source}" → "${target}" birleştirilsin mi?\n\nKaynak kaldırılır, referanslar hedefe taşınır.`))return;try{const d=await request('/v1/speakers/merge',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({sourceId:source,targetId:target})});setStatus(`Birleştirildi: ${(d.summary&&d.summary.movedReferenceCount)||0} referans taşındı.`);await refresh();if(window.sesatlasWorkspace&&window.sesatlasWorkspace.refreshCatalog)window.sesatlasWorkspace.refreshCatalog();}catch(e){setStatus(e.message,true)}}
$('coh-rerun').onclick=()=>refresh();
window.sesatlasCoh={refresh,mergeCluster,mergeAll,mergePair};
})();"""

# Catalog-specific styles ported from the old speakers page; page-level rules
# (body/header/nav/main/:root) are intentionally dropped in favor of the shared
# layout and theme tokens above.
_CATALOG_CSS = """
    .lead,.muted { color:var(--muted); }
    .panel { background:linear-gradient(145deg,#122237,#0c1829); border:1px solid var(--line); border-radius:15px; padding:18px; }
    .toolbar { display:flex; gap:10px; align-items:center; margin:20px 0 14px; flex-wrap:wrap; }
    input[type=search] { min-width:240px; padding:10px 11px; color:var(--text); background:#081422; border:1px solid #3b506d; border-radius:10px; }
    #status { min-height:24px; margin-top:8px; }
    table { width:100%; border-collapse:collapse; font-size:13px; }
    th,td { padding:9px 10px; text-align:left; border-bottom:1px solid rgba(42,61,88,.55); vertical-align:middle; }
    th { color:var(--muted); font-size:11px; text-transform:uppercase; letter-spacing:.4px; white-space:nowrap; }
    th.sortable { cursor:pointer; user-select:none; }
    th.sortable:hover { color:var(--text); }
    td.num,th.num { text-align:right; font-variant-numeric:tabular-nums; }
    tr.deleted td { opacity:.55; }
    .badge { border-radius:999px; padding:2px 9px; font-size:11px; border:1px solid var(--line); white-space:nowrap; }
    .badge.on { color:var(--good); border-color:#2f5f4a; background:rgba(80,211,154,.07); }
    .badge.off { color:var(--bad); border-color:#7c3b47; background:rgba(255,113,132,.08); }
    .badge.warn { color:var(--warn); border-color:#6d5a2c; background:rgba(255,201,99,.08); }
    .issue { border-radius:10px; padding:11px 13px; font-size:13px; line-height:1.45; border:1px solid; margin-bottom:14px; }
    .issue.warn { background:rgba(255,201,99,.08); border-color:#6d5a2c; color:var(--warn); }
    .issue.info { background:rgba(73,189,255,.08); border-color:#33607e; color:#bfe2f6; }
    .chip { display:inline-block; border-radius:999px; padding:2px 8px; font-size:11px; margin:1px 3px 1px 0; border:1px solid #33607e; color:#bfe2f6; background:#0d2136; }
    .rowbtns { display:flex; gap:6px; flex-wrap:wrap; }
    .rowbtns button { padding:7px 10px; font-size:12px; }
    .iconbtn { padding:4px 7px; font-size:12px; line-height:1; color:var(--accent); }
    .renamebox { display:inline-flex; gap:5px; align-items:center; }
    .renamebox input { padding:6px 9px; font-size:13px; min-width:150px; }
    .renamebox button { padding:6px 9px; font-size:12px; }
    #bulkbar { display:none; align-items:center; gap:10px; margin:0 0 12px; padding:10px 14px; border:1px solid var(--accent); border-radius:11px; background:rgba(73,189,255,.08); font-size:13px; font-weight:700; }
    #bulkbar.show { display:flex; }
    #mergePanel { display:none; margin:0 0 14px; padding:14px; border:1px dashed var(--line-strong,#42617f); border-radius:11px; }
    #mergePanel.show { display:block; }
    #mergePanel .field { display:flex; flex-direction:column; gap:5px; font-size:12px; color:var(--muted); }
    label.toggle { display:flex; align-items:center; gap:7px; color:var(--muted); font-size:13px; font-weight:700; cursor:pointer; }
    label.toggle input,td input[type=checkbox],th input[type=checkbox] { width:auto; }
    .footnote { margin-top:10px; font-size:11.5px; color:var(--muted); }
    .more { margin-top:10px; text-align:center; }
    #dupPanel { display:none; margin:0 0 14px; padding:14px; border:1px dashed var(--line-strong,#42617f); border-radius:11px; background:rgba(73,189,255,.04); }
    #dupPanel.show { display:block; }
    .duphead { display:flex; justify-content:space-between; gap:10px; align-items:baseline; flex-wrap:wrap; margin-bottom:10px; }
    .dupsec { margin-top:12px; }
    .dupsechead { display:flex; justify-content:space-between; align-items:center; gap:10px; margin-bottom:8px; font-size:13px; }
    .dupcard { border:1px solid var(--line); border-radius:10px; padding:10px 12px; margin-bottom:8px; background:#0c1b2e; }
    .dupcardhead { display:flex; justify-content:space-between; align-items:center; gap:10px; flex-wrap:wrap; font-size:13px; }
    button.primary { border:1px solid #4bc7ff; }
    :root[data-theme="light"] .panel { background:linear-gradient(145deg,#fff,#f7fafc); }
    :root[data-theme="light"] .dupcard { background:#f0f5f9; }
    :root[data-theme="light"] .chip { background:#e3eef7; color:#0f3c56; border-color:#9cc0da; }
"""

# Page-specific styles (registration widget, catalog, coherence) served together
# at /ui/library.css so the workspace page itself ships no inline stylesheet.
LIBRARY_PAGE_CSS = LIBRARY_CSS + _CATALOG_CSS
