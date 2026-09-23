# ruff: noqa: E501
"""Analysis tools UI: identify, verify, multi-speaker, emotion and transcription.

This is the analysis half of the old single user page. Registration lives in the
Library (``ui/library.py``) through the shared widget in ``ui/enrollment.py``.
"""

TOOLS_UI_HTML = r"""<!doctype html>
<html lang="tr">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Ses Kimliği · Araçlar</title>
  <link rel="stylesheet" href="/ui/base.css">
  <link rel="stylesheet" href="/ui/tools.css">
  <link rel="stylesheet" href="/ui/theme.css"><script defer src="/ui/theme.js"></script>
</head>
<body>
  <main class="shell">
    <div class="intro">
      <div><h1>Analiz aracını seçin</h1><p class="lead">Ses dosyanızı tanıtın, doğrulayın, çözümleyin veya metne çevirin. Konuşmacı kaydı, katalog yönetimi ve bütünlük denetimi Kütüphane ekranındadır.</p></div>
      <div id="ready" class="ready"><span class="dot"></span><span>Servis kontrol ediliyor…</span></div>
    </div>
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
          <label id="drop" class="drop" for="audioFiles" role="button" tabindex="0" aria-label="Ses dosyası seçin veya buraya sürükleyin">
            <input id="audioFiles" type="file" accept="audio/*,.wav,.flac,.mp3,.ogg,.m4a" hidden>
            <span><span class="upload-icon">↥</span><strong id="dropTitle">Ses dosyası seçin veya buraya sürükleyin</strong><p id="dropHelp">WAV veya FLAC önerilir · En fazla 25 saniye</p></span>
          </label>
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
  </main>
<script>
const modeInfo={
  identify:{title:'Kişiyi tanı',hint:'Tek konuşmacı içeren bir ses dosyası yükleyin.',button:'Sesi Tanı',multiple:false,needsId:false},
  verify:{title:'Kimlik doğrula',hint:'Sesin belirttiğiniz kayıtlı konuşmacıya ait olup olmadığını kontrol edin.',button:'Kimliği Doğrula',multiple:false,needsId:true},
  process:{title:'Çoklu konuşmacı analizi',hint:'Kanal ayrımı veya diarization ayarlarına göre tüm konuşmacıları analiz edin.',button:'Sesi Analiz Et',multiple:false,needsId:false},
  emotion:{title:'Akustik duygu analizi',hint:'Duygu sınıfları sesin akustik özelliklerinden çıkarılır; psikolojik teşhis veya metin sentiment analizi değildir.',button:'Duyguyu Analiz Et',multiple:false,needsId:false},
  transcribe:{title:'Türkçe konuşmayı metne çevir',hint:'Ayarlar ekranında etkinleştirilen STT modeli kullanılır; sonuç TXT ve JSON olarak da saklanır.',button:'Metne Çevir',multiple:false,needsId:false}
};
let mode='identify', selectedFiles=[], speakers=[], dataSources=[], lastSourceRef=null, lastPlaybackToken=null;
const $=id=>document.getElementById(id);
function escapeHtml(value){return String(value??'').replace(/[&<>'"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;',"'":'&#39;','"':'&quot;'}[c]));}
function setMode(value){
  mode=value; const info=modeInfo[mode];
  document.querySelector('.workspace').classList.toggle('identify-layout',mode==='identify');
  document.querySelectorAll('.mode').forEach(button=>{const selected=button.dataset.mode===mode;button.classList.toggle('active',selected);button.setAttribute('aria-selected',String(selected));button.tabIndex=selected?0:-1});
  $('workFormPanel').setAttribute('aria-labelledby',`mode-${mode}`);
  $('formTitle').textContent=info.title; $('formHint').textContent=info.hint; $('submit').textContent=info.button;
  $('identityFields').hidden=!info.needsId;
  $('metricField').hidden=!['verify','process'].includes(mode);
  $('audioFiles').multiple=info.multiple; selectedFiles=[]; $('audioFiles').value=''; renderFiles(); clearMessage();
  $('dropTitle').textContent=info.multiple?'Ses dosyalarını seçin veya buraya sürükleyin':'Ses dosyası seçin veya buraya sürükleyin';
  $('dropHelp').textContent='WAV veya FLAC önerilir';
  updateAudioOrigin();
}
function updateAudioOrigin(){const registered=!$('sourceAudioFields').hidden&&$('audioOrigin').value==='source';$('audioDataSourceField').hidden=!registered;$('sourceAudioFileField').hidden=!registered;$('drop').hidden=registered;if(registered&&$('audioDataSource').value)loadSourceAudioInventory();}
function sourceOptions(folderOnly=false){const options=dataSources.filter(s=>s.enabled&&s.managed!==false&&(!folderOnly||s.sourceType==='folder'));const empty=folderOnly?'Kullanılabilir klasör kaynağı yok':'Kullanılabilir veri kaynağı yok';return options.length?options.map(s=>`<option value="${escapeHtml(s.id)}">${escapeHtml(s.name)} · ${escapeHtml(s.sourceType)}</option>`).join(''):`<option value="" selected disabled>${empty}</option>`}
async function loadDataSources(){try{const data=await parseResponse(await fetch('/v1/data-sources'));dataSources=data.sources||[];$('audioDataSource').innerHTML=sourceOptions(true);if($('audioDataSource').value)await loadSourceAudioInventory();}catch(e){showMessage(`Veri kaynakları alınamadı: ${e.message}`)}}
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
  else if(mode==='verify'){const accepted=data.decision==='ACCEPT';html=`${stateBadge(accepted?'DOĞRULANDI':'REDDEDİLDİ',accepted?'':'bad')}<div class="identity">${escapeHtml(data.speakerId)}</div>${scoreVisual(data.similarity)}<div class="metric"><span>Metrik</span><strong>${escapeHtml(data.metric||'cosine')}</strong></div><div class="metric"><span>Reference kanıtı</span><strong>${score(data.referenceEvidence)}</strong></div><div class="metric"><span>Centroid kanıtı</span><strong>${score(data.centroidEvidence)}</strong></div><div class="metric"><span>Karar eşiği (ham skor)</span><strong>${score(data.threshold)}</strong></div>`;}
  else if(mode==='emotion'){const tracks=data.tracks||[];html=`${stateBadge(`${tracks.length} AKIŞ`)}${tracks.length?tracks.map(emotionBlock).join(''):'<div class="empty">Analiz edilebilir konuşma bulunamadı.</div>'}`;}
  else if(mode==='transcribe'){const t=data.transcript||{},segments=t.segments||[];html=`${stateBadge('METNE ÇEVRİLDİ')}<div class="identity">${escapeHtml(t.text||'Metin üretilemedi')}</div><div class="metric"><span>Model</span><strong>${escapeHtml(t.modelName||'—')}</strong></div><div class="metric"><span>İşlem süresi</span><strong>${Number(t.processingTimeSeconds||0).toFixed(3)} sn</strong></div><div class="metric"><span>Segment</span><strong>${segments.length}</strong></div><div class="hint">Çıktı: ${escapeHtml(data.artifacts?.textPath||'—')}</div>`;}
  else {const list=data.speakers||[];html=`${stateBadge(`${list.length} KONUŞMACI`)}${list.length?list.map(speakerBlock).join(''):'<div class="empty">Konuşmacı bulunamadı.</div>'}`;}
  $('result').innerHTML=originalPlayButton()+html+technical(data);
}
async function parseResponse(response){let data;try{data=await response.json();}catch{data={detail:'Sunucudan okunamayan bir yanıt geldi.'};}if(!response.ok)throw new Error(typeof data.detail==='string'?data.detail:JSON.stringify(data.detail||data));return data;}
async function loadStatus(){
  try{const response=await fetch('/ready');const data=await response.json();const ready=response.ok;$('ready').className=`ready ${ready?'good':'bad'}`;$('ready').querySelector('span:last-child').textContent=ready?`Hazır · ${data.components?.embedding||'model'}`:'Servis hazır değil';}
  catch{$('ready').className='ready bad';$('ready').querySelector('span:last-child').textContent='Sunucuya ulaşılamıyor';}
}
async function loadSpeakers(){
  try{const response=await fetch('/v1/speakers');const data=await parseResponse(response);speakers=data.speakers||[];$('speakerCount').textContent=speakers.length?`${speakers.length} kişi kayıtlı`:'Henüz konuşmacı kaydı yok';$('speakerList').innerHTML=speakers.slice(0,12).map(s=>`<span class="speaker-chip">${escapeHtml(s.displayName||s.externalId)}</span>`).join('')+(speakers.length>0?' <a href="/ui/library?tab=catalog" style="color:var(--accent);font-weight:700;text-decoration:none">Katalog →</a>':'');$('speakerOptions').innerHTML=speakers.map(s=>`<option value="${escapeHtml(s.externalId)}">${escapeHtml(s.displayName||'')}</option>`).join('');}
  catch(e){$('speakerCount').textContent='Liste alınamadı';}
}
if(window.sesatlasTabs)window.sesatlasTabs(document.querySelector('.modes'),button=>setMode(button.dataset.mode));
if(window.sesatlasDropKeys)window.sesatlasDropKeys($('drop'),()=>$('audioFiles').click());
$('audioFiles').onchange=event=>setFiles(event.target.files);
$('audioOrigin').onchange=updateAudioOrigin;
$('audioDataSource').onchange=loadSourceAudioInventory;
$('playSourceFile').onclick=playSourceFile;
['dragenter','dragover'].forEach(name=>$('drop').addEventListener(name,event=>{event.preventDefault();$('drop').classList.add('drag');}));
['dragleave','drop'].forEach(name=>$('drop').addEventListener(name,event=>{event.preventDefault();$('drop').classList.remove('drag');}));
$('drop').addEventListener('drop',event=>setFiles(event.dataTransfer.files));
$('workForm').onsubmit=async event=>{
  event.preventDefault();clearMessage();const info=modeInfo[mode];const speakerId=$('speakerId').value.trim();
  const registeredAudio=$('audioOrigin').value==='source';
  if(!registeredAudio&&!selectedFiles.length){showMessage('Lütfen önce bir ses dosyası seçin.');return;}
  if(info.needsId&&!speakerId){showMessage('Lütfen konuşmacı kimliğini girin.');return;}
  if(registeredAudio&&(!$('audioDataSource').value||!$('sourceAudioFile').value)){showMessage('Lütfen veri kaynağı ve ses dosyası seçin.');return;}
  const form=new FormData();
  let endpoint=mode==='identify'?'/v1/identify':mode==='verify'?'/v1/verify':mode==='emotion'?'/v1/emotion':mode==='transcribe'?'/v1/transcribe':'/v1/process';
  if(mode==='verify')form.append('speaker_id',speakerId);
  if(mode==='identify')form.append('all_metrics','true');else if(['verify','process'].includes(mode)&&$('matchingMetric').value)form.append('metric',$('matchingMetric').value);
  form.append('audio_file',selectedFiles[0]);
  $('submit').disabled=true;$('submit').textContent='İşleniyor…';$('result').innerHTML='<div class="empty">Ses analiz ediliyor. İlk model yüklemesi biraz sürebilir…</div>';
  let responsePromise;
  if(registeredAudio){responsePromise=fetch(`/v1/data-sources/${$('audioDataSource').value}/process`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({operation:mode,relativePath:$('sourceAudioFile').value,speakerId,metric:$('matchingMetric').value||null})});}
  else{responsePromise=fetch(endpoint,{method:'POST',body:form});}
  try{const response=await responsePromise;const data=await parseResponse(response);lastSourceRef=registeredAudio?{id:$('audioDataSource').value,path:$('sourceAudioFile').value}:null;lastPlaybackToken=(!registeredAudio&&data&&data.playbackToken)?data.playbackToken:null;renderResult(data);$('announce').textContent='İşlem tamamlandı.';$('result').focus();}
  catch(error){showMessage(error.message);$('result').innerHTML=`<div class="empty">İşlem tamamlanamadı.<br>${escapeHtml(error.message)}</div>`;$('announce').textContent=`İşlem tamamlanamadı. ${error.message}`;$('message').focus();}
  finally{$('submit').disabled=false;$('submit').textContent=info.button;}
};
setMode('identify');loadStatus();loadSpeakers();loadDataSources();
</script>
</body>
</html>"""
