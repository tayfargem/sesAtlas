# ruff: noqa: E501
"""Synchronous browser-side helpers every local UI page can rely on.

These tiny, dependency-free helpers are served at ``/ui/shared.js`` with a plain
(non-deferred) ``<script>`` tag in every page ``<head>``. Page-level inline
scripts run while the document parses, before any deferred script, so wiring
that calls ``window.sesatlasTabs`` / ``window.sesatlasDropKeys`` at the bottom
of a page body must be able to find them immediately. Keeping the helpers here
(rather than bundled into the deferred ``/ui/theme.js``) is what makes that
guarantee.
"""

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
