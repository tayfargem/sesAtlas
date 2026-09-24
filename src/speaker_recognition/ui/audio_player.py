# ruff: noqa: E501
"""Reusable audio player snippet that any UI page can embed.

Provides a floating native ``<audio controls>`` player bar plus a modal
file browser for a registered data source. Everything is name-scoped under
``window.sesatlasPlayer`` so it can coexist with page-level JavaScript.

Public API once embedded::

    sesatlasPlayer.play(url, label)      // load a URL into the floating bar and play
    sesatlasPlayer.playUploaded(token, label) // play a retained upload by token
    sesatlasPlayer.browse(sourceId, title)   // open the data-source file picker modal
    sesatlasPlayer.close()                   // hide the player bar
"""

from __future__ import annotations

_PLAYER_CSS = """\
#sesatlasPlayer{position:fixed;left:0;right:0;bottom:0;z-index:80;display:none}
#sesatlasPlayer.visible{display:block}
.sp-bar{display:flex;align-items:center;gap:12px;padding:10px 14px;background:rgba(9,20,34,.97);border-top:1px solid var(--line,#2a3d58);box-shadow:0 -8px 26px rgba(0,0,0,.35);backdrop-filter:blur(12px)}
.sp-bar audio{flex:1;min-width:0;height:40px}
.sp-label{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:var(--text,#eef4fb);font-size:12.5px;font-weight:700}
.sp-close{flex:0 0 auto;width:32px;height:32px;border:1px solid var(--line,#2a3d58);border-radius:9px;background:#0d1a2c;color:var(--text,#eef4fb);cursor:pointer;font-size:15px;line-height:1}
.sp-close:hover{color:var(--bad,#ff7184);border-color:var(--bad,#ff7184)}
.sp-modal{position:fixed;inset:0;background:rgba(3,8,16,.74);display:none;align-items:center;justify-content:center;z-index:90}
.sp-modal.visible{display:flex}
.sp-card{background:linear-gradient(145deg,#122237,#0c1829);border:1px solid var(--line,#2a3d58);border-radius:15px;padding:18px;width:min(720px,94vw);max-height:84vh;overflow:auto}
.sp-head{display:flex;justify-content:space-between;align-items:center;gap:12px;margin-bottom:6px}
.sp-head h3{margin:0;font-size:16px;color:var(--text,#eef4fb)}
.sp-info{color:var(--muted,#a9b9cc);font-size:12.5px;margin-bottom:10px}
.sp-group{background:#091625;border:1px solid var(--line,#2a3d58);border-radius:11px;margin-top:9px;overflow:hidden}
.sp-group summary{cursor:pointer;padding:10px 12px;font-weight:700;font-size:13px;color:var(--text,#eef4fb);list-style:none}
.sp-group summary::-webkit-details-marker{display:none}
.sp-group summary::before{content:'\\25B8 ';color:var(--accent,#49bdff)}
.sp-group[open] summary::before{content:'\\25BE '}
.sp-group summary .sp-count{color:var(--muted,#a9b9cc);font-weight:600}
.sp-files{display:grid}
.sp-file{display:flex;align-items:center;gap:10px;padding:8px 12px;border-top:1px solid rgba(42,61,88,.5);font-size:12.5px;cursor:pointer;color:var(--text,#eef4fb)}
.sp-file:hover{background:rgba(73,189,255,.09)}
.sp-file .sp-fn{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.sp-file .sp-play{color:var(--accent,#49bdff);font-weight:700}
.sp-empty{color:var(--muted,#a9b9cc);font-size:13px;padding:18px;text-align:center}
.sp-loading{color:var(--muted,#a9b9cc);font-size:13px;padding:14px;text-align:center}
"""

_PLAYER_JS = """\
<script>
(function(){
  if(window.sesatlasPlayer){return;}
  const root=document.createElement('div');root.id='sesatlasPlayer';
  root.innerHTML='<div class="sp-bar"><span class="sp-label" id="spLabel">Hazır</span><audio id="spAudio" controls></audio><button class="sp-close" id="spClose" type="button" title="Kapat">&#10005;</button></div>';
  const modalHost=document.createElement('div');modalHost.id='sesatlasPlayerModal';
  modalHost.innerHTML='<div class="sp-modal" id="spModal"><div class="sp-card"><div class="sp-head"><h3 id="spModalTitle">Kayıt Seç</h3><button class="sp-close" id="spModalClose" type="button" title="Kapat">&#10005;</button></div><div id="spInfo" class="sp-info"></div><div id="spList"></div></div></div>';
  document.body.appendChild(root);document.body.appendChild(modalHost);
  const bar=document.getElementById('spLabel'),audio=document.getElementById('spAudio'),
        modal=document.getElementById('spModal'),list=document.getElementById('spList'),
        info=document.getElementById('spInfo'),titleEl=document.getElementById('spModalTitle');
  let lastFocus=null;
  function esc(v){return String(v==null?'':v).replace(/[&<>'"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;',"'":'&#39;','"':'&quot;'}[c]));}
  function showBar(label){document.getElementById('sesatlasPlayer').classList.add('visible');bar.textContent=label||'Kayıt';}
  function hideBar(){const p=document.getElementById('sesatlasPlayer');p.classList.remove('visible');audio.pause();audio.removeAttribute('src');audio.load();}
  function play(url,label){audio.src=url;showBar(label);audio.play().catch(function(){});}
  function fileRow(sourceId,file,label){
    return '<div class="sp-file" data-url="/v1/data-sources/'+encodeURIComponent(sourceId)+'/audio?path='+encodeURIComponent(file)+'" data-label="'+esc(label).replace(/"/g,'&quot;')+'"><span class="sp-play">&#9654;</span><span class="sp-fn">'+esc(file)+'</span></div>';
  }
  function openModal(){modal.classList.add('visible');lastFocus=document.activeElement;const first=modal.querySelector('button,[href],input:not([disabled]),select:not([disabled]),textarea:not([disabled]),[tabindex]:not([tabindex="-1"])');if(first)first.focus();}
  function closeModal(){modal.classList.remove('visible');if(lastFocus&&typeof lastFocus.focus==='function')lastFocus.focus();lastFocus=null;}
  document.getElementById('spClose').onclick=hideBar;
  document.getElementById('spModalClose').onclick=closeModal;
  modal.addEventListener('keydown',function(e){
    if(e.key!=='Tab')return;
    const focusable=modal.querySelectorAll('button:not([disabled]),[href],input:not([disabled]),select:not([disabled]),textarea:not([disabled]),[tabindex]:not([tabindex="-1"])');
    if(!focusable.length){e.preventDefault();return;}
    const first=focusable[0],last=focusable[focusable.length-1];
    if(e.shiftKey&&(document.activeElement===first||!modal.contains(document.activeElement))){e.preventDefault();last.focus();}
    else if(!e.shiftKey&&document.activeElement===last){e.preventDefault();first.focus();}
  });
  document.addEventListener('keydown',function(e){
    if(e.key!=='Escape')return;
    if(modal.classList.contains('visible')){closeModal();return;}
    if(document.getElementById('sesatlasPlayer').classList.contains('visible')){hideBar();}
  });
  modal.addEventListener('click',function(e){
    if(e.target===modal){closeModal();return;}
    const row=e.target.closest('.sp-file');
    if(row){play(row.dataset.url,row.dataset.label);}
  });
  window.sesatlasPlayer={
    play:play,
    close:hideBar,
    playUploaded:function(token,label){play('/v1/playback/'+encodeURIComponent(token),label);},
    browse:function(sourceId,title){
      titleEl.textContent=title||'Kayıt Dinle';info.textContent='Envanter yükleniyor…';list.innerHTML='<div class="sp-loading">Yükleniyor…</div>';openModal();
      fetch('/v1/data-sources/'+encodeURIComponent(sourceId)+'/files').then(function(r){return r.json().then(function(d){return r.ok?{ok:true,d:d}:{ok:false,d:d};});}).then(function(res){
        if(!res.ok){info.textContent='';list.innerHTML='<div class="sp-empty">'+esc(res.d&&res.d.detail?res.d.detail:'Kayıtlar yüklenemedi.')+'</div>';return;}
        const items=res.d.items||[];const total=items.reduce(function(t,x){return t+(x.files||[]).length;},0);
        info.textContent=items.length+' kişi · '+total+' kayıt';
        if(!items.length){list.innerHTML='<div class="sp-empty">Bu kaynakta dinlenebilir ses dosyası yok.</div>';return;}
        list.innerHTML=items.map(function(g){
          const files=g.files||[];
          return '<details class="sp-group"><summary>'+esc(g.speakerId)+' <span class="sp-count">('+files.length+')</span></summary><div class="sp-files">'+files.map(function(f){return fileRow(sourceId,f,g.speakerId+' · '+f);}).join('')+'</div></details>';
        }).join('');
      }).catch(function(e){info.textContent='';list.innerHTML='<div class="sp-empty">'+esc(e.message)+'</div>';});
    }
  };
})();
</script>
"""


def player_snippet() -> str:
    """Return the CSS + JS block to embed before ``</body>`` on any page."""
    return '<style id="sesatlas-player-css">' + _PLAYER_CSS + "</style>" + _PLAYER_JS


def player_css() -> str:
    """Return only the player stylesheet for bundling into a shared stylesheet."""
    return _PLAYER_CSS


def player_js() -> str:
    """Return only the player script block (for pages that ship the CSS apart)."""
    return _PLAYER_JS


def inject_player(html: str) -> str:
    """Insert the player snippet right before ``</body>`` in a page's HTML."""
    snippet = player_snippet()
    marker = "</body>"
    if marker not in html:
        return html + snippet
    return html.replace(marker, snippet + marker, 1)
