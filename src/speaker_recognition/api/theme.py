# ruff: noqa: E501
"""Shared system-aware light/dark theme assets for local UI pages."""

THEME_CSS = r"""
.theme-toggle{width:38px!important;height:38px!important;padding:0!important;border:1px solid var(--line)!important;border-radius:10px!important;background:var(--panel2,#16263c)!important;color:var(--text,#eef4fb)!important;cursor:pointer!important;font-size:18px!important;line-height:1!important}
.theme-toggle.floating{position:fixed;right:18px;bottom:18px;z-index:50;box-shadow:0 8px 25px rgba(0,0,0,.25)}
:root[data-theme="light"]{color-scheme:light;--bg:#f3f7fb;--panel:#fff;--panel2:#e8f0f8;--line:#c8d6e5;--text:#15243a;--muted:#5c6f85;--accent:#087db4;--good:#087a53;--warn:#9a6300;--bad:#bd3145}
:root[data-theme="light"] body{background:radial-gradient(circle at 12% 0,#d8ebfa,var(--bg) 38%)!important;color:var(--text)!important}
:root[data-theme="light"] header{background:rgba(255,255,255,.92)!important;color:var(--text)!important}
:root[data-theme="light"] .card,:root[data-theme="light"] section,:root[data-theme="light"] .panel,:root[data-theme="light"] .source,:root[data-theme="light"] .mode{background:var(--panel)!important;color:var(--text)!important;box-shadow:0 12px 35px rgba(28,55,86,.08)!important}
:root[data-theme="light"] input,:root[data-theme="light"] select,:root[data-theme="light"] button:not(.primary):not(.success):not(.submit),:root[data-theme="light"] pre,:root[data-theme="light"] .run,:root[data-theme="light"] .metric,:root[data-theme="light"] .stat,:root[data-theme="light"] .chip,:root[data-theme="light"] .speaker-chip,:root[data-theme="light"] .file,:root[data-theme="light"] .drop{background:#f7fafc!important;color:var(--text)!important;border-color:var(--line)!important}
:root[data-theme="light"] nav a.active{color:var(--text)!important;background:var(--panel2)!important}
"""

THEME_JS = r"""(()=>{const root=document.documentElement,key='sesatlas-theme';let saved=null;try{saved=localStorage.getItem(key)}catch{}const system=matchMedia('(prefers-color-scheme: light)').matches?'light':'dark';root.dataset.theme=saved||system;let button=document.getElementById('themeToggle');if(!button){button=document.createElement('button');button.id='themeToggle';button.className='theme-toggle floating';button.type='button';button.setAttribute('aria-label','Temayı değiştir');document.body.appendChild(button)}const paint=()=>{const light=root.dataset.theme==='light';button.textContent=light?'☀':'☾';button.title=light?'Koyu temaya geç':'Açık temaya geç'};button.onclick=()=>{root.dataset.theme=root.dataset.theme==='light'?'dark':'light';try{localStorage.setItem(key,root.dataset.theme)}catch{}paint()};paint()})();"""
