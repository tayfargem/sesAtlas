# ruff: noqa: E501
"""Shared chrome and system-aware theme assets for every local UI page."""

THEME_CSS = r"""
:root{color-scheme:dark;--bg:#07111f;--panel:#101d30;--panel2:#16263c;--surface:#122237;--surface-input:#091625;--surface-code:#06101c;--surface-soft:#173854;--line:#2a3d58;--line-strong:#42617f;--text:#eef4fb;--muted:#a9b9cc;--accent:#49bdff;--accent2:#177db5;--accent-soft:rgba(32,112,164,.34);--good:#50d39a;--warn:#ffc963;--bad:#ff7585;--on-accent:#fff;--canvas-glow:#173657;--header-bg:rgba(7,17,31,.92);--panel-gradient:linear-gradient(145deg,#122237,#0c1829);--shadow:0 18px 45px rgba(0,0,0,.2);--focus-ring:0 0 0 3px rgba(73,189,255,.22);--track:#22344d;--notice-bg:rgba(25,51,78,.72);--notice-text:#cfeaff}
:root[data-theme="light"]{color-scheme:light;--bg:#f3f7fb;--panel:#fff;--panel2:#e8f0f8;--surface:#fff;--surface-input:#f7fafc;--surface-code:#edf3f8;--surface-soft:#dceaf5;--line:#c8d6e5;--line-strong:#8da5bc;--text:#15243a;--muted:#52667d;--accent:#087db4;--accent2:#126da3;--accent-soft:#dbeefa;--good:#087a53;--warn:#8a5800;--bad:#b52b41;--on-accent:#fff;--canvas-glow:#d8ebfa;--header-bg:rgba(255,255,255,.94);--panel-gradient:linear-gradient(145deg,#fff,#f7fafc);--shadow:0 12px 35px rgba(28,55,86,.1);--focus-ring:0 0 0 3px rgba(8,125,180,.2);--track:#d7e2ec;--notice-bg:#e8f4fc;--notice-text:#174665}
html{background:var(--bg)}body{min-height:100vh;background:radial-gradient(circle at 12% 0,var(--canvas-glow),var(--bg) 38%)!important;color:var(--text)!important}
.app-header{position:sticky!important;top:0;z-index:40;display:flex!important;align-items:center!important;justify-content:space-between!important;gap:20px;padding:14px clamp(16px,4vw,52px)!important;background:var(--header-bg)!important;color:var(--text)!important;border-bottom:1px solid var(--line)!important;backdrop-filter:blur(16px)}
.app-brand{display:flex;align-items:center;gap:10px;color:var(--text);font-weight:850;text-decoration:none;white-space:nowrap}.app-logo{display:block;width:36px;height:36px;border:1px solid var(--line);border-radius:11px;object-fit:cover;box-shadow:0 7px 20px rgba(38,151,236,.23)}
.app-nav{display:flex;align-items:center;justify-content:flex-end;gap:6px;flex-wrap:wrap}.app-nav a{padding:8px 11px;border:1px solid transparent;border-radius:9px;color:var(--muted);font-size:13px;font-weight:700;text-decoration:none}.app-nav a:hover{color:var(--text);background:var(--panel2)}.app-nav a.active{color:var(--text)!important;background:var(--panel2)!important;border-color:var(--line)!important}
.theme-toggle{flex:0 0 36px;width:36px!important;height:36px!important;padding:0!important;border:1px solid var(--line)!important;border-radius:9px!important;background:var(--panel2)!important;color:var(--text)!important;cursor:pointer!important;font-size:17px!important;line-height:1!important}
.app-footer{display:flex;justify-content:space-between;gap:20px;align-items:center;width:min(1400px,calc(100% - 32px));margin:42px auto 0;padding:22px 0 28px;border-top:1px solid var(--line);color:var(--muted);font-size:12px}.app-footer nav{display:flex;gap:14px}.app-footer a{color:var(--muted);text-decoration:none}.app-footer a:hover{color:var(--text)}
.version-details{position:relative}.version-details summary{color:var(--muted);cursor:pointer;font-weight:700}.version-grid{position:absolute;right:0;bottom:calc(100% + 9px);z-index:20;display:grid;grid-template-columns:repeat(2,minmax(150px,1fr));gap:7px;width:min(520px,calc(100vw - 32px));padding:12px;background:var(--surface)!important;color:var(--text);border:1px solid var(--line);border-radius:12px;box-shadow:var(--shadow)}.version-grid span{padding:7px 9px;background:var(--surface-input);border:1px solid var(--line);border-radius:8px;overflow-wrap:anywhere}
.card,.panel,.source,.flow,section{background:var(--panel-gradient)!important;color:var(--text)!important;border-color:var(--line)!important;box-shadow:var(--shadow)!important}.mode{background:color-mix(in srgb,var(--panel) 82%,transparent)!important;color:var(--text)!important}.mode.active{background:var(--accent-soft)!important;border-color:var(--accent)!important}.mode span{color:var(--muted)!important}
input,select,textarea,button:not(.primary):not(.success):not(.submit),pre,.run,.bar,.metric-result,.stat,.chip,.speaker-chip,.file,.io div,.node{background:var(--surface-input)!important;color:var(--text)!important;border-color:var(--line)!important}.drop{background:color-mix(in srgb,var(--surface-input) 72%,transparent)!important;color:var(--text)!important;border-color:var(--line-strong)!important}.drop:hover,.drop.drag{background:var(--accent-soft)!important;border-color:var(--accent)!important}.track{background:var(--track)!important}.score-ring::before{background:var(--surface)!important}.icon,.upload-icon,input[type=file].picker::file-selector-button{background:var(--surface-soft)!important;color:var(--accent)!important}.alternatives{background:color-mix(in srgb,var(--warn) 10%,transparent)!important;color:var(--text)!important}.notice{background:var(--notice-bg)!important;color:var(--notice-text)!important;border-color:var(--line-strong)!important}.groups section h2{background:var(--panel2)!important}.field{border-color:var(--line)!important}pre{background:var(--surface-code)!important;color:var(--text)!important}
.modes{grid-template-columns:repeat(auto-fit,minmax(220px,1fr))!important}.primary,.success,.submit{color:var(--on-accent)!important}.metrics .metric{background:var(--surface-input)!important}.metric{border-color:var(--line)!important}.optional,.io code{color:var(--text)!important}.arrow{color:var(--muted)!important}.danger{color:var(--bad)!important}.score-ring{background:conic-gradient(var(--accent) calc(var(--score) * 1%),var(--track) 0)!important}
button,.app-nav a,input,select,textarea,.mode,.node,.drop{transition:border-color .15s ease,background-color .15s ease,color .15s ease,box-shadow .15s ease,transform .15s ease}button:hover:not(:disabled),.app-nav a:hover{filter:brightness(1.08)}button:disabled{opacity:.55;cursor:not-allowed!important}button:focus-visible,a:focus-visible,input:focus-visible,select:focus-visible,textarea:focus-visible,.drop:focus-within,.node:focus-visible{outline:2px solid transparent;box-shadow:var(--focus-ring)!important;border-color:var(--accent)!important}
@media(max-width:760px){.app-header{position:static!important;align-items:flex-start!important;flex-direction:column!important}.app-nav{justify-content:flex-start}.app-nav a{padding:7px 9px}.app-footer{align-items:flex-start;flex-direction:column}.version-grid{left:0;right:auto}}@media(max-width:600px){.modes,.form,.summary,.metrics,.stats{grid-template-columns:1fr!important}.version-grid{grid-template-columns:1fr}}
.jobbar-track{height:9px;background:var(--track,#22344d);border-radius:99px;overflow:hidden}.jobbar-fill{height:100%;background:linear-gradient(90deg,#168ac9,#54d2ff);transition:width .4s ease}.jobbar-text{display:block;font-size:11.5px;color:var(--muted);margin-top:5px;font-variant-numeric:tabular-nums}.jobbar-current{font-size:10.5px;color:#7f93ab;margin-top:2px;word-break:break-all}.job-state{display:inline-block;margin-right:5px;font-weight:800;color:var(--warn,#ffc963)}.job-phase{font-weight:800;color:var(--text)}
.message.error,.message.info{display:block}
.message.info{color:var(--accent)!important;background:var(--accent-soft)!important;border-color:var(--accent)!important}
.app-header{flex-wrap:wrap!important;row-gap:10px!important}
.app-job{flex:1 0 100%;display:flex;align-items:center;gap:12px;flex-wrap:wrap;padding:9px 13px;border:1px solid var(--line)!important;border-radius:12px;background:var(--surface-input)!important}
.app-job[hidden]{display:none!important}
.app-job-track{flex:1 1 190px;min-width:150px;height:8px;border-radius:99px;background:var(--track);overflow:hidden}
.app-job-fill{height:100%;width:0;background:linear-gradient(90deg,#168ac9,#54d2ff);transition:width .4s ease}
.app-job-text{flex:1 1 260px;min-width:0;font-size:12.5px;color:var(--muted);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.app-job-text b{color:var(--text)}
.app-job-actions{display:flex;gap:7px;flex-wrap:wrap}
.app-job-actions button{padding:6px 11px;font-size:12px}
.app-job-actions button:disabled{opacity:.5;cursor:not-allowed!important}
.app-job-error{flex:1 0 100%;color:var(--bad);font-size:12px}
.sr-only{position:absolute!important;width:1px;height:1px;padding:0;margin:-1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap;border:0}
"""

THEME_JS = r"""(()=>{const root=document.documentElement,key='sesatlas-theme';let saved=null;try{saved=localStorage.getItem(key)}catch{}const system=matchMedia('(prefers-color-scheme: light)').matches?'light':'dark';root.dataset.theme=saved||system;const favicon=document.createElement('link');favicon.rel='icon';favicon.type='image/jpeg';favicon.href='/ui/logo';document.head.appendChild(favicon);const routes=[['/ui/tools','Araçlar'],['/ui/library','Kütüphane'],['/ui/data','Veri Kaynakları'],['/ui/dashboard','Dashboard'],['/ui/architecture','Sistem'],['/ui/settings','Ayarlar']];const current=location.pathname;let header=document.querySelector('body > header');if(!header){header=document.createElement('header');document.body.prepend(header)}header.className='app-header';header.innerHTML=`<a class="app-brand" href="/ui/tools"><img class="app-logo" src="/ui/logo" alt="SesAtlas logosu"><span>SesAtlas</span></a><nav class="app-nav" aria-label="Ana menü">${routes.map(([path,label])=>`<a href="${path}" class="${current===path?'active':''}"${current===path?' aria-current="page"':''}>${label}</a>`).join('')}<button id="themeToggle" class="theme-toggle" type="button" aria-label="Temayı değiştir"></button></nav>`;let footer=document.querySelector('body > footer');if(!footer){footer=document.createElement('footer');document.body.appendChild(footer)}footer.className='app-footer';footer.innerHTML='<span>SesAtlas · Yerel ses kimliği ve analiz çalışma alanı</span><nav aria-label="Yardımcı bağlantılar"><a href="/docs">API</a><a href="/ui/architecture">Mimari</a></nav>';const button=document.getElementById('themeToggle');const paint=()=>{const light=root.dataset.theme==='light';button.textContent=light?'☀':'☾';button.title=light?'Koyu temaya geç':'Açık temaya geç'};button.onclick=()=>{root.dataset.theme=root.dataset.theme==='light'?'dark':'light';try{localStorage.setItem(key,root.dataset.theme)}catch{}paint()};paint()})();"""

SHARED_JS = r"""window.sesatlasEsc=v=>String(v??'').replace(/[&<>'"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;',"'":'&#39;','"':'&quot;'}[c]));
window.sesatlasDollar=id=>document.getElementById(id);
window.sesatlasRequest=async(url,options)=>{const r=await fetch(url,options);if(r.status===204)return null;let d=null;try{d=await r.json()}catch{}if(!r.ok){const detail=d&&typeof d.detail==='string'?d.detail:(d&&d.detail?JSON.stringify(d.detail):`HTTP ${r.status}`);throw new Error(detail)}return d};
window.sesatlasStatus=(text,bad=false)=>{const e=document.getElementById('status');if(!e)return;e.textContent=text;e.className=bad?'bad':'good'};
window.sesatlasSetStatus=(text,kind='')=>{const e=document.getElementById('status');if(!e)return;e.textContent=text;e.className=kind};
window.sesatlasTabs=function(root,onActivate){
  if(!root)return null;
  const tabs=[...root.querySelectorAll('[role="tab"]')];
  if(!tabs.length)return null;
  function mark(tab){tabs.forEach(item=>{const selected=item===tab;item.setAttribute('aria-selected',String(selected));item.tabIndex=selected?0:-1})}
  function select(tab,focus){mark(tab);if(focus&&tab.focus)tab.focus();if(onActivate)onActivate(tab)}
  tabs.forEach((tab,index)=>{
    tab.addEventListener('click',()=>select(tab,false));
    tab.addEventListener('keydown',event=>{
      if(event.key==='Home'||event.key==='End'){event.preventDefault();select(event.key==='Home'?tabs[0]:tabs[tabs.length-1],true);return}
      if(event.key!=='ArrowRight'&&event.key!=='ArrowLeft')return;
      event.preventDefault();
      const step=event.key==='ArrowRight'?1:-1;
      select(tabs[(index+step+tabs.length)%tabs.length],true);
    });
  });
  mark(tabs.find(tab=>tab.getAttribute('aria-selected')==='true')||tabs[0]);
  return{tabs,select};
};
window.sesatlasDropKeys=function(element,open){
  if(!element)return;
  element.addEventListener('keydown',event=>{
    if(event.key!=='Enter'&&event.key!==' '&&event.key!=='Spacebar')return;
    event.preventDefault();
    open();
  });
};
"""

THEME_JS += SHARED_JS

VERSION_JS = r"""(()=>{const footer=document.querySelector('.app-footer');if(!footer)return;const product=footer.querySelector('span');const details=document.createElement('details');details.className='version-details';details.innerHTML='<summary>Backend sürümleri</summary><div class="version-grid"><span>Sürüm bilgisi yükleniyor…</span></div>';footer.insertBefore(details,footer.querySelector('nav'));fetch('/v1/version').then(response=>{if(!response.ok)throw new Error('version unavailable');return response.json()}).then(data=>{product.textContent=`SesAtlas v${data.application} · Yerel ses kimliği ve analiz çalışma alanı`;const devices=data.devices||{};const deviceLine=Object.entries(devices).filter(([,v])=>v&&v!=='disabled').map(([k,v])=>`${k}: ${v}`).join(' · ');product.title=deviceLine?`Cihazlar — ${deviceLine}`:product.title;const grid=details.querySelector('.version-grid');grid.replaceChildren(...Object.entries(data.algorithms).map(([name,version])=>{const item=document.createElement('span');item.textContent=`${name} v${version}`;return item}),...Object.entries(data.runtime).map(([name,backend])=>{const item=document.createElement('span');item.textContent=`${name}: ${backend}`;return item}),...Object.entries(devices).map(([name,device])=>{const item=document.createElement('span');item.textContent=`⚙ ${name}: ${device}`;return item}))}).catch(()=>{details.querySelector('.version-grid').textContent='Sürüm bilgisi alınamadı.'})})();"""

THEME_JS += VERSION_JS

JOB_WATCHER_JS = r"""window.sesatlasJobPhase={upload:'Dosyalar yükleniyor',enroll:'Konuşmacı kaydediliyor'};
window.sesatlasJobBar=function(job){const pct=Number(job.percent||0);const state=job.state&&job.state!=='running'?`<span class="job-state">${job.state==='paused'?'⏸ Duraklatıldı':'⛔ Durduruldu'}</span> `:'';const phase=(window.sesatlasJobPhase[job.phase]||'');const phaseTag=phase?`<span class="job-phase">${phase}</span> · `:'';const idle=job.state&&job.state!=='running';const stale=idle||Number(job.lastUpdateAgeSeconds||0)<=4?'':` · son ilerleme ${Number(job.lastUpdateAgeSeconds).toFixed(0)} sn önce`;return `<div class="jobbar"><div class="jobbar-track"><div class="jobbar-fill" style="width:${Math.max(2,pct)}%"></div></div><span class="jobbar-text">${state}${phaseTag}${job.done}/${job.total} · %${pct.toFixed?pct.toFixed(1):pct} · ${Number(job.elapsedSeconds||0).toFixed(0)} sn${job.errors?` · ${job.errors} hata`:''}${stale}</span></div>${job.currentFile?`<div class="jobbar-current">${String(job.currentFile)}</div>`:''}`};
window.sesatlasRunWithProgress=function(postPromise,onTick,onSettled,onIdleTick){let settled=false;const t0=Date.now();const timer=setInterval(async()=>{if(settled)return;try{const d=await(await fetch('/v1/jobs/active')).json();if(settled)return;if(d.active){onTick(d)}else if(onIdleTick){onIdleTick((Date.now()-t0)/1000)}}catch(e){}},700);const finish=(value,error)=>{if(settled)return;settled=true;setTimeout(()=>{clearInterval(timer);onSettled(value,error)},200)};postPromise.then(v=>finish(v,null)).catch(e=>finish(null,e))};"""

THEME_JS += JOB_WATCHER_JS

JOB_STRIP_JS = r"""window.sesatlasJobStrip=(function(){
const ID='appJobStrip',POLL=1000;
let host=null,timer=null,lastActionKey='',lastAnnounce='',errorTimer=0;
const esc=window.sesatlasEsc||(v=>String(v??''));
const labels={upload:'Dosyalar yükleniyor',enroll:'Konuşmacı kaydediliyor'};
function errorNode(){return host.querySelector('.app-job-error')}
function say(text){const node=errorNode();node.textContent=text;if(errorTimer)clearTimeout(errorTimer);if(text)errorTimer=setTimeout(()=>{node.textContent=''},6000)}
function friendly(message){const text=String(message||'');if(text==='Job was stopped')return 'Kayıt durduruldu; tamamlanan konuşmacılar kataloğa kaydedildi.';if(/already running/i.test(text))return 'Sistemde başka bir ağır iş sürüyor; lütfen onun bitmesini bekleyin.';if(/^No active job/i.test(text))return'Çalışan bir iş yok.';return text}
function actions(job){
  if(!job.controllable)return '';
  if(job.phase==='upload')return '<button type="button" disabled>Duraklat</button><button type="button" disabled>Durdur</button>';
  const toggle=job.state==='paused'?'<button type="button" data-jobact="resume">Devam</button>':'<button type="button" data-jobact="pause">Duraklat</button>';
  return toggle+'<button type="button" data-jobact="stop" class="danger">Durdur</button>';
}
function render(job){
  host.hidden=false;
  const pct=Math.max(0,Math.min(100,Number(job.percent||0)));
  host.querySelector('.app-job-fill').style.width=pct.toFixed(1)+'%';
  const state=job.state==='paused'?' · duraklatıldı':job.state==='cancelled'?' · durduruldu':'';
  const phase=labels[job.phase]||'';
  const current=job.currentFile?` · ${job.currentFile}`:'';
  host.querySelector('.app-job-text').innerHTML=`<b>${esc(phase||'Ağır iş')}</b> ${job.done}/${job.total} · %${pct.toFixed(1)}${esc(state)}${esc(current)}${job.phase==='upload'?' · yükleme bitince kontroller açılır':''}${job.controllable?'':' · bu iş duraklatılamaz'}`;
  const key=`${job.controllable?'1':'0'}|${job.phase}|${job.state}`;
  if(key!==lastActionKey){lastActionKey=key;host.querySelector('.app-job-actions').innerHTML=actions(job)}
  const announce=`${phase||'Ağır iş'} ${job.done}/${job.total}${state}`;
  if(announce!==lastAnnounce){lastAnnounce=announce;host.querySelector('.app-job-live').textContent=announce}
}
function hide(){host.hidden=true;host.querySelector('.app-job-fill').style.width='0%';host.querySelector('.app-job-actions').innerHTML='';host.querySelector('.app-job-live').textContent='';lastActionKey='';lastAnnounce='';say('')}
async function tick(){
  try{
    const job=await window.sesatlasRequest('/v1/jobs/active');
    if(job&&job.active)render(job);else hide();
  }catch(e){}
}
async function act(action,button){
  button.disabled=true;
  try{await window.sesatlasRequest(`/v1/jobs/${action}`,{method:'POST'});say('')}catch(e){say(friendly(e&&e.message))}
  finally{await tick()}
}
function mount(){
  if(host)return;
  const header=document.querySelector('.app-header')||document.body;
  host=document.createElement('div');
  host.id=ID;host.className='app-job';host.hidden=true;host.setAttribute('role','status');host.setAttribute('aria-live','polite');
  host.innerHTML='<div class="app-job-track" aria-hidden="true"><div class="app-job-fill"></div></div><span class="app-job-text" aria-hidden="true"></span><div class="app-job-actions"></div><div class="app-job-error" role="alert"></div><span class="app-job-live sr-only"></span>';
  host.addEventListener('click',event=>{const button=event.target.closest('[data-jobact]');if(!button||button.disabled)return;act(button.dataset.jobact,button)});
  header.appendChild(host);
}
function start(){mount();if(!timer)timer=setInterval(tick,POLL);tick()}
document.addEventListener('visibilitychange',()=>{if(!document.hidden)tick()});
start();
return{start,stop:()=>{if(timer)clearInterval(timer);timer=null},refresh:tick};
})();"""

THEME_JS += JOB_STRIP_JS
