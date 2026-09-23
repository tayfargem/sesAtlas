# ruff: noqa: E501
"""Library management UI: registration, catalog and coherence tabs.

The page composes the shared registration widget (``enrollment.py``), the
verbatim speaker catalog (moved here from the old ``speakers.py`` page) and a
coherence health panel backed by ``GET /v1/coherence``. Tabs are plain HTML
panels toggled by an isolated script; deep links use ``?tab=`` (default
``coherence``) and ``?source=<id>`` to pre-select a data source in the
registration widget.
"""

from speaker_recognition.ui.enrollment import ENROLLMENT_WIDGET_HTML, ENROLLMENT_WIDGET_JS

# Catalog content moved verbatim from the old speakers page (global-scope JS on
# purpose: inline onclick handlers reference those functions directly).
_CATALOG_HTML = '<h1>Konuşmacı Kataloğu</h1><p class="lead">Kayıtlı konuşmacıları arayın, sıralayın, toplu silin/geri açın, birleştirin veya referanslarını yönetin. Kimlik benzersizdir; görünen adlar aynı olabilir. Silme ve birleştirme sonrası arama indeksi anında yenilenir.</p><div class="toolbar"><input id="search" type="search" placeholder="Ara (kimlik veya görünen ad)" oninput="onSearch()"><select id="statusFilter" onchange="render()"><option value="active">Aktif</option><option value="deleted">Silinenler</option><option value="all">Tümü</option></select><button onclick="load()">Yenile</button><button onclick="exportCsv()">CSV indir</button><button onclick="toggleMerge()">Birleştir…</button><button onclick="toggleDuplicates()">Yinelenenleri bul…</button><span id="count" class="muted"></span></div><div id="bulkbar"><span id="bulkInfo"></span><button class="danger" onclick="bulkAction(\'delete\')">Seçilenleri sil</button><button class="primary" onclick="bulkAction(\'restore\')">Seçilenleri geri aç</button><button onclick="clearSelection()">Seçimi bırak</button></div><div id="mergePanel"><div style="display:flex;gap:14px;align-items:end;flex-wrap:wrap"><div class="field"><span>Kaynak (yutulacak kişi)</span><select id="mergeSource"></select></div><div class="field"><span>Hedef (kalacak kişi)</span><select id="mergeTarget"></select></div><button class="primary" onclick="submitMerge()">Birleştir</button><button onclick="toggleMerge(false)">Vazgeç</button></div><div class="footnote">Birleştirmede kaynak kişinin tüm referansları hedef kişiye taşınır, hedefin merkez vektörleri etkilenen modeller için yeniden hesaplanır ve kaynak kimliği katalogdan kaldırılır.</div></div><div id="dupPanel"><div class="duphead"><strong>Yinelenen kişiler</strong><span class="muted" id="dupMeta"></span></div><div id="dupBody" class="muted">Yükleniyor…</div></div><div class="panel" style="padding:6px 12px"><div style="overflow-x:auto"><table><thead><tr><th style="width:34px"><input type="checkbox" id="selAll" onchange="toggleAll(this)"></th><th class="sortable" data-key="externalId" onclick="sortBy(\'externalId\')">Kimlik <span id="s-externalId"></span></th><th class="sortable" data-key="displayName" onclick="sortBy(\'displayName\')">Görünen ad <span id="s-displayName"></span></th><th>Modeller</th><th class="sortable num" data-key="profileCount" onclick="sortBy(\'profileCount\')">Profil <span id="s-profileCount"></span></th><th>Durum</th><th class="sortable" data-key="updatedAt" onclick="sortBy(\'updatedAt\')">Güncellenme <span id="s-updatedAt"></span></th><th>İşlemler</th></tr></thead><tbody id="rows"></tbody></table></div><div id="moreRow" class="more"></div><div class="footnote">Model rozetleri, konuşmacı imzasının hangi embedding modeliyle çıkarıldığını gösterir (üzerine gelinince yaklaşım ve boyut görünür). Yeni kayıtlarda kimlik otomatik üretilir; görünen ad serbestçe tekrarlanabilir.</div></div><div id="warnings" class="issue warn" style="display:none"></div><div id="status"></div>'

_CATALOG_JS = "const $=id=>document.getElementById(id),esc=v=>String(v??'').replace(/[&<>'\"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;',\"'\":'&#39;','\"':'&quot;'}[c])),jattr=v=>esc(String(v??'').replace(/\\\\/g,'\\\\\\\\').replace(/'/g,\"\\\\'\")),attr=v=>String(v).replace(/[^A-Za-z0-9_-]/g,'');\nlet speakers=[],openRefs={},modelsInfo={},selected=new Set(),renaming=null,sortKey='externalId',sortDir=1,pageLimit=200;\nconst PAGE_SIZE=200;\nasync function request(url,options){const r=await fetch(url,options);if(r.status===204)return null;const d=await r.json().catch(()=>null);if(!r.ok){const detail=d&&(typeof d.detail==='string'?d.detail:JSON.stringify(d.detail));throw new Error(detail||('HTTP '+r.status))}return d}\nfunction status(x,bad=false){const e=$('status');e.className=bad?'bad':'good';e.textContent=x}\nfunction onSearch(){pageLimit=PAGE_SIZE;render()}\nfunction sortBy(key){if(sortKey===key)sortDir=-sortDir;else{sortKey=key;sortDir=1}render()}\nasync function load(){try{const [data,info,configStatus]=await Promise.all([request('/v1/speakers?includeInactive=true'),request('/v1/embedding-models').catch(()=>null),request('/v1/speakers/config-status').catch(()=>null)]);speakers=data.speakers||[];(info&&info.models||[]).forEach(m=>{modelsInfo[m.key]=m});selected.clear();openRefs={};renaming=null;render();if(configStatus&&configStatus.mismatchedSpeakerCount>0){$('warnings').style.display='block';$('warnings').innerHTML=`<b>⚠ ${configStatus.mismatchedSpeakerCount} konuşmacı yapılandırma uyumsuzluğu</b><br>Mevcut ayarlarla kaydedilmemiş konuşmacılar var. Kimlik tanıma doğruluğu etkilenebilir. Bu konuşmacıları yeniden kaydetmeyi düşünün.`}else{$('warnings').style.display='none'}}catch(e){status(e.message,true)}}\nfunction filteredSpeakers(){const term=$('search').value.trim().toLowerCase(),st=$('statusFilter').value,key=sortKey;const list=speakers.filter(s=>(st==='all'||(st==='deleted'?!s.active:s.active))&&(!term||(s.externalId+' '+(s.displayName||'')).toLowerCase().includes(term)));const val=s=>key==='displayName'?(s.displayName||''):key==='externalId'?s.externalId.toLowerCase():Number(s[key]||0);return list.slice().sort((a,b)=>{const va=val(a),vb=val(b);return (va<vb?-1:va>vb?1:0)*sortDir})}\nfunction render(){const list=filteredSpeakers(),shown=list.slice(0,pageLimit);\n['externalId','displayName','profileCount','updatedAt'].forEach(k=>{$('s-'+k).textContent=k===sortKey?(sortDir>0?'▲':'▼'):''});\n$('count').textContent=`${list.length}/${speakers.length} kişi`;\n$('rows').innerHTML=shown.length?shown.map(s=>{\nconst deleted=!s.active,id=s.externalId;\nconst badges=(s.models||[]).map(m=>`<span class=\"chip\" title=\"${esc((modelsInfo[m.modelKey]?.approach)||m.modelKey)}${m.dimension?' · '+m.dimension+' boyut':''}\\nReferans: ${m.referenceCount}\">${esc(modelsInfo[m.modelKey]?.label||m.modelKey)}</span>`).join('')||'<span class=\"muted\">—</span>';\nconst configWarn=s.configMismatch?`<span class=\"badge warn\" title=\"Yapılandırma uyumsuzluğu: Bu konuşmacı farklı ayarlarla kaydedilmiş\">⚠</span>`:'';\nconst checked=selected.has(id);\nreturn `<tr class=\"${deleted?'deleted':''}\" data-id=\"${esc(id)}\">\n<td><input type=\"checkbox\" ${checked?'checked':''} onchange=\"toggleSel('${jattr(id)}',this.checked)\"></td>\n<td><strong>${esc(id)}</strong> <button class=\"iconbtn\" title=\"Kimliği kopyala\" onclick=\"copyId('${jattr(id)}')\">⧉</button></td>\n<td>${renaming===id?`<span class=\"renamebox\"><input id=\"rnInput\" value=\"${esc(s.displayName??'')}\" placeholder=\"Görünen ad\"><button class=\"primary\" onclick=\"submitRename('${jattr(id)}')\">✓</button><button onclick=\"cancelRename()\">✕</button></span>`:`<span>${esc(s.displayName||'—')}</span> <button class=\"iconbtn\" title=\"Yeniden adlandır\" ${deleted?'disabled':''} onclick=\"startRename('${jattr(id)}')\">✎</button>`}</td>\n<td>${badges}${configWarn}</td>\n<td class=\"num\">${s.profileCount??0}</td>\n<td><span class=\"badge ${deleted?'off':'on'}\">${deleted?'Silinmiş':'Aktif'}</span></td>\n<td class=\"muted\">${new Date(s.updatedAt).toLocaleString('tr-TR')}</td>\n<td><div class=\"rowbtns\">\n${!deleted?`<button onclick=\"toggleRefs('${jattr(id)}',this)\">Referanslar ▾</button>`:''}\n${deleted?`<button class=\"primary\" onclick=\"restoreOne('${jattr(id)}')\">Geri aç</button>`:`<button class=\"danger\" onclick=\"removeOne('${jattr(id)}')\">Sil</button>`}\n</div></td></tr>\n${openRefs[id]?`<tr><td colspan=\"8\"><details class=\"ref\" open><summary>Referanslar · ${esc(id)}</summary><div class=\"refswrap\" id=\"refs-${attr(id)}\">Yükleniyor…</div></details></td></tr>`:''}`\n}).join(''):'<tr><td colspan=\"8\" class=\"muted\">Kayıt bulunamadı.</td></tr>';\n$('moreRow').innerHTML=list.length>shown.length?`<button onclick=\"pageLimit+=${PAGE_SIZE};render()\">Daha fazla göster (${list.length-shown.length} kayıt)</button>`:'';\nupdateBulkbar(list)}\nfunction updateBulkbar(visible){const all=document.querySelectorAll('tr[data-id] input[type=checkbox]');const selAll=$('selAll');const visibleChecked=[...all].filter(x=>x.checked);selAll.indeterminate=visibleChecked.length>0&&visibleChecked.length<all.length;selAll.checked=all.length>0&&visibleChecked.length===all.length;\nconst n=selected.size;$('bulkbar').classList.toggle('show',n>0);if(n>0)$('bulkInfo').textContent=`${n} kişi seçildi`}\nfunction toggleSel(id,on){on?selected.add(id):selected.delete(id);updateBulkbar()}\nfunction toggleAll(box){document.querySelectorAll('tr[data-id]').forEach(tr=>{const id=tr.dataset.id;if(!id)return;const cb=tr.querySelector('input[type=checkbox]');if(cb)cb.checked=box.checked;box.checked?selected.add(id):selected.delete(id)});updateBulkbar()}\nfunction clearSelection(){selected.clear();render()}\nasync function copyId(id){try{await navigator.clipboard.writeText(id);status(`${id} panoya kopyalandı.`)}catch(e){status('Kopyalanamadı: '+id,true)}}\nfunction startRename(id){renaming=id;render();const inp=$('rnInput');if(inp){inp.focus();inp.select();inp.onkeydown=e=>{if(e.key==='Enter')submitRename(inp.closest('tr').dataset.id);else if(e.key==='Escape')cancelRename()}}}\nfunction cancelRename(){renaming=null;render()}\nasync function submitRename(id){const value=$('rnInput').value.trim();try{await request(`/v1/speakers/${encodeURIComponent(id)}`,{method:'PATCH',headers:{'Content-Type':'application/json'},body:JSON.stringify({displayName:value})});renaming=null;status(`Görünen ad güncellendi: ${id}`);await load()}catch(e){status(e.message,true)}}\nasync function bulkAction(action){const ids=[...selected];if(!ids.length)return;const verb=action==='delete'?'silinsin':'geri açılsın';if(!confirm(`${ids.length} kişi ${verb} mi?\\n\\n${action==='delete'?'Silme geri alınabilir (\"Tümü\" filtresi ile).':'Arama indeksi yenilenecek.'}`))return;try{const d=await request('/v1/speakers/bulk',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action,speakerIds:ids})});status(`${d.changed.length} kişi işlendi${d.unchanged.length?` (${d.unchanged.length} zaten istenen durumda)`:''}.`);await load()}catch(e){status(e.message,true)}}\nfunction toggleMerge(force){const panel=$('mergePanel'),show=typeof force==='boolean'?force:!panel.classList.contains('show');panel.classList.toggle('show',show);if(show){const active=speakers.filter(s=>s.active);const opts=id=>active.filter(s=>s.externalId!==id).map(s=>`<option value=\"${esc(s.externalId)}\">${esc(s.displayName?s.displayName+' · ':'')}${esc(s.externalId)}</option>`).join('');$('mergeTarget').innerHTML=opts(null);$('mergeSource').innerHTML=opts($('mergeTarget').value);$('mergeTarget').onchange=()=>{$('mergeSource').innerHTML=opts($('mergeTarget').value)}}}\nasync function submitMerge(){const source=$('mergeSource').value,target=$('mergeTarget').value;if(!source||!target){status('Kaynak ve hedef seçilmelidir.',true);return}if(source===target){status('Kaynak ve hedef farklı olmalıdır.',true);return}if(!confirm(`\"${source}\" kişisi \"${target}\" içine birleştirilsin mi?\\n\\nReferanslar taşınır, merkez vektörler yeniden hesaplanır ve \"${source}\" kimliği katalogdan kaldırılır.`))return;try{const d=await request('/v1/speakers/merge',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({sourceId:source,targetId:target})});status(`Birleştirildi: ${d.summary.movedReferenceCount} referans taşındı, ${d.summary.droppedDuplicateCount} yinelenen atıldı.`);toggleMerge(false);await load()}catch(e){status(e.message,true)}}\nasync function removeOne(id){if(!confirm(`\"${id}\" silinsin mi?\\n\\nKayıt kalıcı olarak silinmez; \"Silinenler\" filtresi ile geri açabilirsiniz.`))return;try{await request(`/v1/speakers/${encodeURIComponent(id)}`,{method:'DELETE'});selected.delete(id);status(`${id} silindi (geri açılabilir).`);await load()}catch(e){status(e.message,true)}}\nasync function restoreOne(id){try{await request(`/v1/speakers/${encodeURIComponent(id)}/restore`,{method:'POST'});status(`${id} geri açıldı.`);await load()}catch(e){status(e.message,true)}}\nasync function exportCsv(){const list=filteredSpeakers();if(!list.length){status('Dışa aktarılacak kayıt yok.',true);return}const head=['Kimlik','Gorunen ad','Durum','Profil sayisi','Modeller','Olusturma','Guncellenme'];const escCell=v=>`\"${String(v??'').replaceAll('\"','\"\"')}\"`;const lines=[head.join(',')].concat(list.map(s=>[s.externalId,s.displayName||'',s.active?'aktif':'silinmis',s.profileCount??0,(s.models||[]).map(m=>`${m.modelKey}(r:${m.referenceCount})`).join(' | '),s.createdAt||'',s.updatedAt||''].map(escCell).join(',')));const blob=new Blob(['\\ufeff'+lines.join('\\r\\n')],{type:'text/csv;charset=utf-8'});const a=document.createElement('a');a.href=URL.createObjectURL(blob);const ts=new Date().toISOString().slice(0,19).replace(/[:T]/g,'-');a.download=`konusmacilar-${ts}.csv`;a.click();URL.revokeObjectURL(a.href);status(`${list.length} kayıt CSV olarak indirildi.`)}\nasync function toggleRefs(id){if(openRefs[id]){delete openRefs[id];render();return}openRefs[id]=true;render();await fillRefs(id)}\nasync function fillRefs(id){const box=$('refs-'+attr(id));if(!box)return;try{const refs=(await request(`/v1/speakers/${encodeURIComponent(id)}/references`)).references;box.innerHTML=refs.length?`<table><thead><tr><th>#</th><th>Kaynak</th><th>Model</th><th>Süre</th><th>Kalite</th><th>Durum</th><th></th></tr></thead><tbody>${refs.map(r=>`<tr><td>${r.id}</td><td title=\"${esc(r.sourceName||'')}\">${esc((r.sourceName||'').split(/[\\\\/]/).pop()||'—')}${r.recordingId?` <span class=\"muted\">(${esc(r.recordingId)})</span>`:''}</td><td><span class=\"chip\" title=\"${esc((modelsInfo[r.modelKey]||{}).approach||'')}\">${esc((modelsInfo[r.modelKey]||{}).label||r.modelKey)}</span></td><td class=\"num\">${Number(r.speechDurationSeconds||0).toFixed(1)} sn</td><td class=\"num\">${Number(r.qualityScore||0).toFixed(2)}</td><td><span class=\"badge ${r.active?'on':'off'}\">${r.active?'aktif':'pasif'}</span></td><td><button class=\"danger\" onclick=\"removeRef('${jattr(id)}',${r.id})\">Sil</button></td></tr>`).join('')}</tbody></table>`:'<div class=\"muted\">Bu model için kayıtlı referans yok.</div>'}catch(e){box.textContent=e.message}}\nasync function removeRef(id,referenceId){if(!confirm(`Referans #${referenceId} silinsin mi? Aktif referans seti ve centroid yeniden hesaplanacak.`))return;try{const d=await request(`/v1/speakers/${encodeURIComponent(id)}/references/${referenceId}`,{method:'DELETE'});status(`Referans silindi; aktif referans sayısı: ${d.referenceCount}`);await load();if(openRefs[id])await fillRefs(id)}catch(e){status(e.message,true)}}\nlet dupOpen=false,dupData=null;\nasync function toggleDuplicates(){dupOpen=!dupOpen;$('dupPanel').classList.toggle('show',dupOpen);if(dupOpen)await loadDuplicates()}\nasync function loadDuplicates(){try{const d=await request('/v1/speakers/duplicates');dupData=d;renderDuplicates()}catch(e){$('dupBody').textContent='';status(e.message,true)}}\nfunction renderDuplicates(){const d=dupData,meta=$('dupMeta'),body=$('dupBody');if(!d){meta.textContent='';body.innerHTML='<div class=\"muted\">Sonuç yok.</div>';return}const pct=v=>`${(v*100).toFixed(1)}%`;\nif(!d.enabled){meta.textContent='';body.innerHTML='<div class=\"muted\">Kopya tespiti kapalı: <code>speaker_management.dedup_enabled</code> veya <code>search.enabled</code> etkinleştirilmeli.</div>';return}\nconst mergedCount=d.autoMergeCandidates.reduce((n,c)=>n+c.memberIds.length-1,0);\nmeta.innerHTML=`${d.catalogSize} aktif kişi · ${d.autoMergeCandidates.length} grup (${mergedCount} otomatik birleştirme) · ${d.suggestions.length} öneri · eşik ≥${pct(d.duplicateThreshold)} · ${esc(d.metric)}`;\nif(!d.autoMergeCandidates.length&&!d.suggestions.length){body.innerHTML='<div class=\"muted\">Benzer konuşmacı bulunamadı.</div>';return}\nbody.innerHTML='';\nif(d.autoMergeCandidates.length){const sec=document.createElement('div');sec.className='dupsec';sec.innerHTML=`<div class=\"dupsechead\"><strong>Otomatik birleştirme (≥${pct(d.duplicateThreshold)})</strong><button class=\"primary\" onclick=\"autoMergeAll()\">Tüm grupları birleştir (${d.autoMergeCandidates.length})</button></div>`;body.appendChild(sec);d.autoMergeCandidates.forEach(c=>{const card=document.createElement('div');card.className='dupcard';card.innerHTML=`<div class=\"dupcardhead\"><span><b class=\"good\">${esc(c.canonicalId)}</b> ← ${c.memberIds.filter(id=>id!==c.canonicalId).map(esc).join(', ')}</span><button class=\"primary\" onclick=\"autoMergeCluster('${jattr(c.canonicalId)}')\">Grubu birleştir</button></div><div class=\"footnote\">Benzerlik: ${c.scores.map(s=>`${esc(s.sourceId)}↔${esc(s.targetId)} <b>${pct(s.score)}</b>`).join(' · ')}<br>Referanslar: ${c.memberIds.map(id=>`${esc(id)}:${c.referenceCounts[id]??0}`).join(' · ')}</div>`;body.appendChild(card)})}\nif(d.suggestions.length){const sec=document.createElement('div');sec.className='dupsec';sec.innerHTML=`<div class=\"dupsechead\"><strong>Manuel birleştirme önerileri (${pct(d.suggestionThreshold)}–${pct(d.duplicateThreshold)})</strong></div>`;body.appendChild(sec);const t=document.createElement('table');t.innerHTML=`<thead><tr><th>Benzerlik</th><th>Kaynak</th><th>Hedef</th><th></th></tr></thead><tbody>${d.suggestions.map(s=>`<tr><td class=\"num\">${pct(s.score)}</td><td>${esc(s.sourceId)}</td><td>${esc(s.targetId)}</td><td><button class=\"primary\" onclick=\"mergeSuggestion('${jattr(s.sourceId)}','${jattr(s.targetId)}')\">Birleştir</button></td></tr>`).join('')}</tbody>`;sec.appendChild(t)}\n}\nasync function autoMergeCluster(canonicalId){const n=dupData.autoMergeCandidates.find(c=>c.canonicalId===canonicalId);if(!n)return;const ids=n.memberIds.filter(id=>id!==canonicalId);if(!confirm(`\"${canonicalId}\" grubu birleştirilsin mi?\\n\\n${ids.join(', ')} → ${canonicalId} (${ids.length} kimlik yutulur, referanslar taşınır).`))return;await doAutoMerge({canonicalIds:[canonicalId]})}\nasync function autoMergeAll(){const all=dupData.autoMergeCandidates;const total=all.reduce((n,c)=>n+c.memberIds.length-1,0);if(!all.length){status('Birleştirilecek grup yok.',true);return}if(!confirm(`${all.length} grup birleştirilsin mi?\\n\\nHedef kimlikler kalır; ${total} kimlik yutulur, referanslar taşınır ve arama indeksi yenilenir.`))return;await doAutoMerge({})}\nasync function doAutoMerge(body){try{const d=await request('/v1/speakers/duplicates/auto-merge',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});if(d.status==='NO_DUPLICATES')status('Birleştirilecek grup yok.');else status(`${d.clusterCount} grup birleştirildi; ${d.movedReferenceCount} referans taşındı.`);await load();await loadDuplicates()}catch(e){status(e.message,true)}}\nasync function mergeSuggestion(source,target){if(!confirm(`Öneri birleştirilsin mi?\\n\\n\"${source}\" → \"${target}\" (referanslar taşınır, kaynak kaldırılır).`))return;try{const d=await request('/v1/speakers/merge',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({sourceId:source,targetId:target})});status(`Birleştirildi: ${d.summary.movedReferenceCount} referans taşındı, ${d.summary.droppedDuplicateCount} yinelenen atıldı.`);await load();await loadDuplicates()}catch(e){status(e.message,true)}}\nload();"

_COH_HTML = """<div class="coh-toolbar">
  <h2 style="margin:0">Bütünlük</h2>
  <button id="coh-rerun" class="primary" type="button">Raporu yenile</button>
  <span id="coh-status" class="coh-status coh-ok">Bütünlük raporu bekleniyor…</span>
</div>
<div id="coh-meta" class="coh-meta"></div>
<div id="coh-issues"></div>
<div id="coh-checks"></div>"""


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
function reEnrollButton(){return `<button class="primary" type="button" onclick="window.sesatlasLibrary&&window.sesatlasLibrary.switchTab('register')">Yeniden kaydet</button>`}
function renderIssue(issue){
  const label=issueNames[issue.kind]||issue.kind;
  const action=issue.action==='merge'?`<button type="button" onclick="document.getElementById('coh-dup')&&document.getElementById('coh-dup').scrollIntoView({behavior:'smooth'})">Yinelenenler bölümü</button>`:(issue.action==='re-enroll'?reEnrollButton():'');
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
  if(!d.enabled)return `<section class="card coh-section" id="coh-dup"><div class="card-head"><h2>Yinelenen kişiler</h2><div class="hint">Kopya tespiti kapalı: <code>speaker_management.dedup_enabled</code> veya <code>search.enabled</code> etkinleştirilmeli (Ayarlar ekranı).</div></div></section>`;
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
async function doAutoMerge(body){try{const d=await request('/v1/speakers/duplicates/auto-merge',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});setStatus(d.status==='NO_DUPLICATES'?'Birleştirilecek grup yok.':`${d.clusterCount||0} grup birleştirildi · ${d.movedReferenceCount||0} referans taşındı.`);await refresh();if(window.sesatlasLibrary&&window.sesatlasLibrary.refreshCatalog)window.sesatlasLibrary.refreshCatalog();}catch(e){setStatus(e.message,true)}}
function mergeCluster(canonicalId){const list=(report&&report.checks&&report.checks.duplicates&&report.checks.duplicates.autoMergeCandidates)||[];const c=list.find(x=>x.canonicalId===canonicalId);if(!c)return;const ids=(c.memberIds||[]).filter(id=>id!==canonicalId);if(!confirm(`"${canonicalId}" grubu birleştirilsin mi?\n\n${ids.join(', ')} → ${canonicalId} (${ids.length} kimlik yutulur, referanslar taşınır).`))return;doAutoMerge({canonicalIds:[canonicalId]})}
function mergeAll(){const list=(report&&report.checks&&report.checks.duplicates&&report.checks.duplicates.autoMergeCandidates)||[];if(!list.length){setStatus('Birleştirilecek grup yok.',true);return}if(!confirm(`${list.length} grup birleştirilsin mi? Referanslar taşınır ve arama indeksi yenilenir.`))return;doAutoMerge({})}
async function mergePair(source,target){if(!confirm(`"${source}" → "${target}" birleştirilsin mi?\n\nKaynak kaldırılır, referanslar hedefe taşınır.`))return;try{const d=await request('/v1/speakers/merge',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({sourceId:source,targetId:target})});setStatus(`Birleştirildi: ${(d.summary&&d.summary.movedReferenceCount)||0} referans taşındı.`);await refresh();if(window.sesatlasLibrary&&window.sesatlasLibrary.refreshCatalog)window.sesatlasLibrary.refreshCatalog();}catch(e){setStatus(e.message,true)}}
$('coh-rerun').onclick=()=>refresh();
window.sesatlasCoh={refresh,mergeCluster,mergeAll,mergePair};
})();"""

_LIBRARY_JS = r"""(()=>{
const tabs=['register','catalog','coherence'];
const params=new URLSearchParams(location.search);
let activeTab=params.get('tab');
if(!tabs.includes(activeTab))activeTab='coherence';
function switchTab(name){
  if(!tabs.includes(name))return;
  activeTab=name;
  document.querySelectorAll('.libtab').forEach(b=>{const selected=b.dataset.libtab===name;b.classList.toggle('active',selected);b.setAttribute('aria-selected',String(selected));b.tabIndex=selected?0:-1});
  document.querySelectorAll('.tabpanel').forEach(p=>p.classList.toggle('active',p.id==='panel-'+name));
  params.set('tab',name);
  history.replaceState(null,'',location.pathname+'?'+params.toString());
  if(name==='catalog'&&typeof window.load==='function')window.load();
  if(name==='coherence'&&window.sesatlasCoh)window.sesatlasCoh.refresh();
}
function refreshCatalog(){if(typeof window.load==='function')window.load()}
async function loadStatus(){
  try{const response=await fetch('/ready');const data=await response.json();const ready=response.ok;const el=document.getElementById('ready');el.className='ready '+(ready?'good':'bad');el.querySelector('span:last-child').textContent=ready?`Hazır · ${(data.components&&data.components.embedding)||'model'}`:'Servis hazır değil';}
  catch{const el=document.getElementById('ready');el.className='ready bad';el.querySelector('span:last-child').textContent='Sunucuya ulaşılamıyor';}
}
if(window.sesatlasTabs)window.sesatlasTabs(document.querySelector('.libtabs'),tab=>switchTab(tab.dataset.libtab));
window.sesatlasLibrary={switchTab,refreshCatalog};
switchTab(activeTab);
const source=params.get('source');
if(activeTab==='register'&&source&&window.sesatlasEnrollment)window.sesatlasEnrollment.preselectSource(source);
loadStatus();
})();"""

# Base layout styles shared with the Tools page (analysis half of the old
# single user page). Kept inline so light/dark tokens come from theme.css and
# this block only manages layout.
_BASE_CSS = """
    :root { color-scheme: dark; --bg:#07111f; --panel:#101d30; --panel2:#16263c; --line:#2a3d58; --text:#eef4fb; --muted:#9fb0c5; --accent:#49bdff; --accent2:#177db5; --good:#50d39a; --warn:#ffc963; --bad:#ff7585; }
    :root[data-theme="light"] { color-scheme:light; --bg:#f3f7fb; --panel:#fff; --panel2:#e8f0f8; --line:#c8d6e5; --text:#15243a; --muted:#5c6f85; --accent:#087db4; --accent2:#126da3; --good:#087a53; --warn:#9a6300; --bad:#bd3145; }
    * { box-sizing:border-box; }
    [hidden] { display:none !important; }
    body { margin:0; min-height:100vh; background:radial-gradient(circle at 12% 0,#173657 0,var(--bg) 38%); color:var(--text); font-family:Inter,ui-sans-serif,system-ui,sans-serif; }
    button,input,select { font:inherit; }
    .shell { width:min(1250px,calc(100% - 32px)); margin:34px auto 70px; }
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
    .tech { display:block; }
    .identity { margin:13px 0 3px; font-size:27px; font-weight:850; overflow-wrap:anywhere; }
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
    :root[data-theme="light"] .card,:root[data-theme="light"] .mode { background:var(--panel); }
    :root[data-theme="light"] input[type=text],:root[data-theme="light"] select,:root[data-theme="light"] input[type=file].picker,:root[data-theme="light"] .drop,:root[data-theme="light"] .file { background:#f7fafc;color:var(--text); }
    details { margin-top:14px; }
    summary { color:var(--muted); cursor:pointer; font-size:12px; }
    pre { max-height:260px; overflow:auto; padding:11px; color:#bcd0e4; background:#06101c; border-radius:9px; white-space:pre-wrap; overflow-wrap:anywhere; font-size:11px; }
    .speakers { padding:19px 20px; }
    .speaker-list { display:flex; flex-wrap:wrap; gap:7px; margin-top:12px; }
    .speaker-chip { padding:7px 9px; border:1px solid var(--line); background:#0a1727; border-radius:999px; color:#cbd8e7; font-size:12px; }
    .message { display:none; margin-top:12px; padding:11px 12px; border-radius:10px; color:var(--bad); background:rgba(255,117,133,.1); border:1px solid rgba(255,117,133,.3); font-size:13px; line-height:1.4; }
    .quickbar { display:flex; align-items:center; gap:12px; flex-wrap:wrap; padding:12px 14px; margin:14px 0; border:1px solid var(--line); border-radius:12px; background:rgba(16,29,48,.6); }
    .quickbar a { color:var(--accent); font-weight:800; text-decoration:none; }
    .libtabs { display:flex; gap:6px; border-bottom:1px solid var(--line); margin-bottom:22px; flex-wrap:wrap; }
    .libtab { padding:11px 16px; background:transparent; border:1px solid transparent; border-bottom-width:2px; color:var(--muted); font-weight:800; font-size:13.5px; cursor:pointer; border-top-left-radius:10px; border-top-right-radius:10px; }
    .libtab:hover { color:var(--text); }
    .libtab.active { color:var(--text); background:var(--panel2); border-color:var(--line); border-bottom-color:var(--accent); }
    .tabpanel { display:none; }
    .tabpanel.active { display:block; }
    .pick { display:flex; gap:9px; align-items:center; padding:7px 10px; border-radius:9px; background:#091625; margin-top:6px; font-size:12.5px; }
    .pick input { width:auto; }
    .coh-toolbar { display:flex; align-items:center; gap:12px; margin-bottom:14px; flex-wrap:wrap; }
    .coh-meta { color:var(--muted); font-size:12.5px; margin-bottom:8px; }
    .coh-status { display:inline-flex; padding:5px 10px; border-radius:999px; font-size:12px; font-weight:800; }
    .coh-ok { background:rgba(80,211,154,.12); color:var(--good); }
    .coh-issues { background:rgba(255,201,99,.14); color:var(--warn); }
    .coh-section { margin-bottom:18px; }
    .coh-chips { display:flex; flex-wrap:wrap; gap:6px; margin-top:10px; }
    .coh-actions { display:flex; gap:8px; flex-wrap:wrap; margin-top:12px; }
    .coh-actions button { padding:9px 12px; font-size:12.5px; }
    .quick-settings { margin-bottom:18px; }
    .qs-body { padding:14px 21px 18px; }
    .qs-toggle { display:flex; align-items:center; gap:9px; font-weight:800; font-size:14px; color:var(--text); cursor:pointer; }
    .qs-toggle input { width:auto; }
    .qs-help { margin:9px 0 0; }
    .qs-help b { color:var(--text); }
    .qs-fields { display:grid; grid-template-columns:1fr 1fr; gap:12px; margin-top:15px; }
    .qs-fields input[type=number] { width:100%; padding:10px 11px; color:var(--text); background:#081422; border:1px solid #3b506d; border-radius:10px; outline:none; font:inherit; }
    .qs-fields input[type=number]:focus { border-color:var(--accent); box-shadow:0 0 0 3px rgba(73,189,255,.1); }
    .qs-fields input[type=number]:disabled { opacity:.45; }
    #en-quickStatus { margin-top:10px; }
    input[type=search].filter-input { width:100%; min-width:0; padding:10px 11px; color:var(--text); background:#081422; border:1px solid #3b506d; border-radius:10px; }
    :root[data-theme="light"] input[type=search].filter-input { background:#f7fafc; color:var(--text); }
    .choices { max-height:230px; overflow:auto; display:grid; gap:6px; margin-top:8px; padding:9px; border:1px solid var(--line); border-radius:10px; background:rgba(7,18,32,.4); }
    .choices .empty { min-height:0; padding:14px; }
    .picker-actions { display:flex; align-items:center; gap:8px; flex-wrap:wrap; margin-top:8px; }
    .picker-actions button { padding:6px 10px; font-size:12px; }
    .bulk-preview { margin:14px 0 4px; padding:12px 14px; border:1px solid var(--line); border-radius:12px; background:rgba(16,29,48,.6); font-size:13px; line-height:1.45; }
    .bulk-preview-ids { display:flex; flex-wrap:wrap; gap:5px; margin-top:8px; }
    .file .file-name { display:flex; flex-direction:column; min-width:0; }
    .file .file-size { flex:0 0 auto; color:var(--muted); font-size:12px; }
    @media(max-width:590px){ .qs-fields{grid-template-columns:1fr} }
    @media(max-width:850px){ .modes{grid-template-columns:1fr 1fr}.workspace{grid-template-columns:1fr}.side{grid-template-columns:1fr 1fr}.intro{align-items:start} }
    @media(max-width:590px){ .shell{margin-top:24px}.intro{display:block}.ready{margin-top:13px}.modes,.fields,.side{grid-template-columns:1fr}.drop{min-height:180px} }
"""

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

_LIBRARY_TEMPLATE = r"""<!doctype html>
<html lang="tr">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Ses Kimliği · Kütüphane</title>
  <style>__CSS__</style>
  <link rel="stylesheet" href="/ui/theme.css">
  <script defer src="/ui/theme.js"></script>
</head>
<body>
  <main class="shell">
    <div class="intro">
      <div><h1>Kütüphane</h1><p class="lead">Konuşmacı kaydı, katalog yönetimi ve bütünlük denetimi tek ekranda. Veri Kaynakları ekranındaki "Kayıt" bağlantısı bu sayfanın Kayıt sekmesine derin bağlantı ile açılır.</p></div>
      <div id="ready" class="ready"><span class="dot"></span><span>Servis kontrol ediliyor…</span></div>
    </div>
    <nav class="libtabs" role="tablist" aria-label="Kütüphane bölümleri">
      <button class="libtab" type="button" role="tab" id="libtab-register" aria-controls="panel-register" aria-selected="false" tabindex="-1" data-libtab="register">Kayıt</button>
      <button class="libtab" type="button" role="tab" id="libtab-catalog" aria-controls="panel-catalog" aria-selected="false" tabindex="-1" data-libtab="catalog">Katalog</button>
      <button class="libtab" type="button" role="tab" id="libtab-coherence" aria-controls="panel-coherence" aria-selected="true" tabindex="0" data-libtab="coherence">Bütünlük</button>
    </nav>
    <section id="panel-register" class="tabpanel" role="tabpanel" aria-labelledby="libtab-register"><div role="tabpanel" id="en-workFormPanel" aria-labelledby="en-mode-enroll">__ENROLL_HTML__</div></section>
    <section id="panel-catalog" class="tabpanel" role="tabpanel" aria-labelledby="libtab-catalog">__CATALOG_HTML__</section>
    <section id="panel-coherence" class="tabpanel" role="tabpanel" aria-labelledby="libtab-coherence">__COH_HTML__</section>
  </main>
<script>
__CATALOG_JS__
</script>
<script>
__ENROLL_JS__
</script>
<script>
__COH_JS__
</script>
<script>
__LIBRARY_JS__
</script>
</body>
</html>"""

LIBRARY_UI_HTML = (
    _LIBRARY_TEMPLATE.replace("__CSS__", _BASE_CSS + _CATALOG_CSS)
    .replace("__ENROLL_HTML__", ENROLLMENT_WIDGET_HTML)
    .replace("__ENROLL_JS__", ENROLLMENT_WIDGET_JS)
    .replace("__CATALOG_HTML__", _CATALOG_HTML)
    .replace("__CATALOG_JS__", _CATALOG_JS)
    .replace("__COH_HTML__", _COH_HTML)
    .replace("__COH_JS__", _COH_JS)
    .replace("__LIBRARY_JS__", _LIBRARY_JS)
)
