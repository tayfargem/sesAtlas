# ruff: noqa: E501
"""Single workspace page backing every legacy UI route of the application.

The page owns the shell, intro (with the "Konuşmacı kaydet" action and the
``#ready`` service indicator), a five-tab bar (Kaynaklar / Kayıt / Analiz /
Katalog / Bütünlük) and the composition of the data-source inventory
(``data.py``), the registration widget (``enrollment.py``), the analysis panel
(``tools.py``) and the catalog/coherence panels (``library.py``). Legacy routes
redirect here with a ``?tab=`` deep link; the default tab is ``register``.

Every piece of JavaScript is an IIFE; the catalog panel exposes
``window.sesatlasCatalog`` (with ``load`` etc.) so the tab manager and other
panels refresh it through that namespace instead of the old global ``load``.
The tab manager is exposed as ``window.sesatlasWorkspace`` so panels can switch
tabs (``switchTab``) or refresh the catalog (``refreshCatalog``). The player
stylesheet is bundled into :data:`WORKSPACE_CSS` so the delivered page ships no
inline ``<style>`` block.
"""

from speaker_recognition.ui.audio_player import player_css, player_js
from speaker_recognition.ui.data import DATA_CSS, DATA_JS, DATA_MAIN_HTML
from speaker_recognition.ui.enrollment import ENROLLMENT_WIDGET_HTML, ENROLLMENT_WIDGET_JS
from speaker_recognition.ui.library import _CATALOG_HTML, _CATALOG_JS, _COH_HTML, _COH_JS
from speaker_recognition.ui.tools import TOOLS_JS, TOOLS_MAIN_HTML

# Page-level rules: panel heading sizing (catalog/data headings were demoted to
# h2 under the page's single h1) and the enrollment mode grid, which must stay
# three columns even though tools.css narrows every ``.modes`` to two.
_WORKSPACE_EXTRAS_CSS = r"""
.ws-panel h2:first-child,.ws-head h2{margin:0 0 7px;font-size:clamp(24px,3vw,32px);letter-spacing:-.035em}
.ws-panel > .lead,.ws-head .lead{margin:0 0 18px}
.ws-head{margin-bottom:18px}
.en-modes{grid-template-columns:repeat(3,1fr)}
"""

# Bundled at /ui/workspace.css: the player snippet no longer carries an inline
# <style>, and the data-source panel gets its own (scoped) stylesheet.
WORKSPACE_CSS = player_css() + DATA_CSS + _WORKSPACE_EXTRAS_CSS

_WORKSPACE_JS = r"""(()=>{
const tabs=['sources','register','analysis','catalog','coherence'];
const params=new URLSearchParams(location.search);
const LAST_TAB_KEY='sesatlas-last-tab';
function readLastTab(){try{return localStorage.getItem(LAST_TAB_KEY)}catch{return null}}
function writeLastTab(name){try{localStorage.setItem(LAST_TAB_KEY,name)}catch{}}
// Precedence: explicit ?tab= (deep links from other pages) > last visited tab > default.
let activeTab=params.get('tab');
if(!tabs.includes(activeTab))activeTab=tabs.includes(readLastTab())?readLastTab():'register';
function switchTab(name){
  if(!tabs.includes(name))return;
  activeTab=name;
  document.querySelectorAll('.libtab').forEach(b=>{const selected=b.dataset.libtab===name;b.classList.toggle('active',selected);b.setAttribute('aria-selected',String(selected));b.tabIndex=selected?0:-1;});
  document.querySelectorAll('.tabpanel').forEach(p=>p.classList.toggle('active',p.id==='panel-'+name));
  params.set('tab',name);
  history.replaceState(null,'',location.pathname+'?'+params.toString());
  writeLastTab(name);
  if(name==='catalog'&&window.sesatlasCatalog)window.sesatlasCatalog.load();
  if(name==='coherence'&&window.sesatlasCoh)window.sesatlasCoh.refresh();
  if(name==='analysis'&&window.sesatlasAnalysis)window.sesatlasAnalysis.refresh();
  if(name==='sources'&&window.sesatlasSources)window.sesatlasSources.refresh();
}
function refreshCatalog(){if(window.sesatlasCatalog)window.sesatlasCatalog.load()}
async function loadStatus(){
  try{
    const response=await fetch('/ready');
    const data=await response.json();
    const ready=response.ok;
    const el=document.getElementById('ready');
    el.className='ready '+(ready?'good':'bad');
    el.querySelector('span:last-child').textContent=ready?`Hazır · ${(data.components&&data.components.embedding)||'model'}`:'Servis hazır değil';
  }catch{
    const el=document.getElementById('ready');
    el.className='ready bad';
    el.querySelector('span:last-child').textContent='Sunucuya ulaşılamıyor';
  }
}
window.sesatlasTabs(document.querySelector('.libtabs'),tab=>switchTab(tab.dataset.libtab));
window.sesatlasWorkspace={switchTab,refreshCatalog};
switchTab(activeTab);
const source=params.get('source');
if(activeTab==='register'&&source&&window.sesatlasEnrollment)window.sesatlasEnrollment.preselectSource(source);
loadStatus();
})();"""

_WORKSPACE_TEMPLATE = r"""<!doctype html>
<html lang="tr">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Ses Kimliği · Çalışma Alanı</title>
  <link rel="stylesheet" href="/ui/base.css">
  <link rel="stylesheet" href="/ui/library.css">
  <link rel="stylesheet" href="/ui/tools.css">
  <link rel="stylesheet" href="/ui/workspace.css">
  <link rel="stylesheet" href="/ui/theme.css"><script src="/ui/shared.js"></script><script defer src="/ui/theme.js"></script>
</head>
<body>
  <main class="shell">
    <div class="intro">
      <div><h1>Çalışma Alanı</h1><p class="lead">Ses kaynakları, konuşmacı kaydı, analiz, katalog ve bütünlük denetimi tek ekranda; her görevin tek akışı vardır.</p></div>
      <div class="intro-side"><a class="intro-action" href="/ui/workspace?tab=register">Konuşmacı kaydet</a><div id="ready" class="ready"><span class="dot"></span><span>Servis kontrol ediliyor…</span></div></div>
    </div>
    <nav class="libtabs" role="tablist" aria-label="Çalışma alanı bölümleri">
      <button class="libtab" type="button" role="tab" id="libtab-sources" aria-controls="panel-sources" aria-selected="false" tabindex="-1" data-libtab="sources">Kaynaklar</button>
      <button class="libtab" type="button" role="tab" id="libtab-register" aria-controls="panel-register" aria-selected="true" tabindex="0" data-libtab="register">Kayıt</button>
      <button class="libtab" type="button" role="tab" id="libtab-analysis" aria-controls="panel-analysis" aria-selected="false" tabindex="-1" data-libtab="analysis">Analiz</button>
      <button class="libtab" type="button" role="tab" id="libtab-catalog" aria-controls="panel-catalog" aria-selected="false" tabindex="-1" data-libtab="catalog">Katalog</button>
      <button class="libtab" type="button" role="tab" id="libtab-coherence" aria-controls="panel-coherence" aria-selected="false" tabindex="-1" data-libtab="coherence">Bütünlük</button>
    </nav>
    <section id="panel-sources" class="tabpanel ws-panel" role="tabpanel" aria-labelledby="libtab-sources">__DATA_HTML__</section>
    <section id="panel-register" class="tabpanel ws-panel" role="tabpanel" aria-labelledby="libtab-register"><div role="tabpanel" id="en-workFormPanel" aria-labelledby="en-mode-enroll">__ENROLL_HTML__</div></section>
    <section id="panel-analysis" class="tabpanel ws-panel" role="tabpanel" aria-labelledby="libtab-analysis">__TOOLS_MAIN_HTML__</section>
    <section id="panel-catalog" class="tabpanel ws-panel" role="tabpanel" aria-labelledby="libtab-catalog">__CATALOG_HTML__</section>
    <section id="panel-coherence" class="tabpanel ws-panel" role="tabpanel" aria-labelledby="libtab-coherence">__COH_HTML__</section>
  </main>
<script>
__CATALOG_JS__
</script>
<script>
__ENROLL_JS__
</script>
<script>
__TOOLS_JS__
</script>
<script>
__DATA_JS__
</script>
<script>
__COH_JS__
</script>
<script>
__WORKSPACE_JS__
</script>
__PLAYER_JS__
</body>
</html>"""

WORKSPACE_UI_HTML = (
    _WORKSPACE_TEMPLATE.replace("__ENROLL_HTML__", ENROLLMENT_WIDGET_HTML)
    .replace("__ENROLL_JS__", ENROLLMENT_WIDGET_JS)
    .replace("__CATALOG_HTML__", _CATALOG_HTML)
    .replace("__CATALOG_JS__", _CATALOG_JS)
    .replace("__TOOLS_MAIN_HTML__", TOOLS_MAIN_HTML)
    .replace("__TOOLS_JS__", TOOLS_JS)
    .replace("__DATA_HTML__", DATA_MAIN_HTML)
    .replace("__DATA_JS__", DATA_JS)
    .replace("__COH_HTML__", _COH_HTML)
    .replace("__COH_JS__", _COH_JS)
    .replace("__WORKSPACE_JS__", _WORKSPACE_JS)
    .replace("__PLAYER_JS__", player_js())
)
