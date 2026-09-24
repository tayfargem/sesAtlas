# ruff: noqa: E501
"""Shared page layout stylesheet served at ``/ui/base.css``.

Both the Library and Tools pages used to inline an almost identical ~80-line
layout block. The rules live here so the two pages cannot drift; page-specific
rules (catalog, coherence, analysis extras) stay in their own pages and
``theme.css`` remains the final, system-aware override layer.

Layering contract: design tokens (``:root``) live only in ``theme.css``; this
sheet is layout-only and consumes them via ``var(...)``. The recommended target
order is ``theme.css`` (tokens + chrome) → ``base.css`` (layout) → page CSS →
scoped overrides. Today the workspace links them in the opposite order and
``theme.css`` wins through ``!important``; flipping the order without removing
those ``!important`` rules needs a visual QA pass and is deferred.
"""

BASE_CSS = r"""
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
    .file .file-name { display:flex; flex-direction:column; min-width:0; }
    .file .file-name em { white-space:normal; overflow-wrap:anywhere; }
    .file .file-dur { color:var(--muted); font-variant-numeric:tabular-nums; }
    .file .file-dur.warn { color:var(--warn); font-weight:700; }
    .file .file-size { flex:0 0 auto; color:var(--muted); font-size:12px; }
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
    .original-audio-action { margin:var(--space-3) 0; }
    .audio-action { border-color:var(--accent); background:rgba(73,189,255,.12); color:var(--accent); }
    .catalog-link { color:var(--accent); font-weight:700; text-decoration:none; }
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
    @media(max-width:850px){ .workspace{grid-template-columns:1fr}.side{grid-template-columns:1fr 1fr}.intro{align-items:start} }
    @media(max-width:590px){ .shell{margin-top:24px}.intro{display:block}.ready{margin-top:13px}.modes,.fields,.side{grid-template-columns:1fr}.drop{min-height:180px} }
"""

# Library-only rules that live beside the shared layout. They are harmless on
# other pages (they simply never match) and keep the catalog/coherence/registration
# styling in one file instead of being duplicated per page.
LIBRARY_CSS = r"""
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
    .libtabs { display:flex; gap:6px; border-bottom:1px solid var(--line); margin-bottom:22px; flex-wrap:wrap; }
    .libtab { padding:11px 16px; background:transparent; border:1px solid transparent; border-bottom-width:2px; color:var(--muted); font-weight:800; font-size:13.5px; cursor:pointer; border-top-left-radius:10px; border-top-right-radius:10px; }
    .libtab:hover { color:var(--text); }
    .libtab.active { color:var(--text); background:var(--panel2); border-color:var(--line); border-bottom-color:var(--accent); }
    .merge-layout{display:flex;gap:var(--space-3);align-items:end;flex-wrap:wrap}
    .catalog-table-panel{padding:var(--space-2) var(--space-3)}
    .table-scroll{overflow-x:auto}
    .select-col{width:34px}
    .coh-title{margin:0}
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
    @media(max-width:590px){ .qs-fields{grid-template-columns:1fr} }
"""

# Tools-only extras: source-first layout, batch results table and the
# score/diagram visuals that only the analysis page renders.
TOOLS_CSS = r"""
    .shell { width:min(1120px,calc(100% - 32px)); }
    .modes { grid-template-columns:repeat(2,1fr); }
    .intro-side { display:flex; flex-direction:column; align-items:flex-end; gap:10px; }
    .intro-action { padding:9px 15px; border:1px solid var(--accent); border-radius:11px; background:rgba(73,189,255,.12); color:var(--accent); font-weight:800; text-decoration:none; white-space:nowrap; }
    .intro-action:hover { background:rgba(73,189,255,.2); }
    .tool-section { margin-bottom:18px; }
    .sources { display:grid; grid-template-columns:repeat(4,1fr); gap:10px; padding:6px 21px 22px; }
    .source { position:relative; display:block; min-height:100px; padding:14px 14px 14px 42px; text-align:left; color:var(--text); background:rgba(16,29,48,.75); border:1px solid var(--line); border-radius:14px; cursor:pointer; }
    .source input { position:absolute; opacity:0; pointer-events:none; }
    .source strong { display:block; margin-bottom:5px; }
    .source span { display:block; color:#b3c4d7; font-size:12px; line-height:1.35; }
    .source:hover { border-color:#477099; transform:translateY(-1px); }
    .source.active { background:linear-gradient(145deg,rgba(32,112,164,.72),rgba(21,69,113,.72)); border-color:var(--accent); box-shadow:0 0 0 3px rgba(73,189,255,.08); }
    .source.active::before { content:"✓"; position:absolute; left:11px; top:50%; transform:translateY(-50%); width:20px; height:20px; display:grid; place-items:center; border-radius:50%; background:var(--accent); color:#06202f; font-size:12px; font-weight:900; }
    .source:has(input:focus-visible) { outline:2px solid var(--accent); outline-offset:2px; }
    .tool-body { padding:18px 21px 22px; }
    .picker-actions { display:flex; align-items:center; gap:8px; flex-wrap:wrap; margin-top:8px; }
    .picker-actions button { padding:6px 10px; font-size:12px; }
    .choices { max-height:240px; overflow:auto; display:grid; gap:2px; margin-top:8px; padding:9px; border:1px solid var(--line); border-radius:10px; background:rgba(7,18,32,.4); }
    .choices .empty { min-height:40px; padding:12px; }
    .file-check { display:flex; align-items:center; gap:9px; padding:7px 10px; border-radius:9px; background:#091625; margin-top:6px; font-size:12.5px; overflow-wrap:anywhere; }
    .file-check input { width:auto; }
    .file-check .model-chip { margin-left:auto; padding:2px 8px; border-radius:999px; background:rgba(73,189,255,.1); color:var(--accent); font-size:11px; white-space:nowrap; font-style:normal; }
    .notice { padding:15px 18px; border:1px solid var(--line-strong); border-radius:13px; background:var(--notice-bg); color:var(--notice-text); line-height:1.5; font-size:13px; }
    .batch-results { margin-top:18px; }
    .batch-body { padding:14px 21px 22px; }
    .batch-progress { max-width:640px; margin-bottom:12px; }
    .csv-export { padding:9px 14px; margin-bottom:12px; border:1px solid var(--accent); border-radius:10px; background:rgba(73,189,255,.12); color:var(--accent); font-weight:800; cursor:pointer; }
    .batch-toolbar { display:flex; align-items:center; gap:10px; flex-wrap:wrap; margin-bottom:12px; }
    .batch-toolbar .csv-export { margin-bottom:0; }
    .batch-filter-label { font-weight:700; font-size:13px; white-space:nowrap; }
    .batch-toolbar .filter-input { flex:1 1 220px; min-width:160px; }
    .batch-table .batch-empty { color:var(--muted); text-align:center; }
    .batch-table-wrap { overflow:auto; border:1px solid var(--line); border-radius:12px; }
    .batch-table { width:100%; border-collapse:collapse; font-size:13px; }
    .batch-table th,.batch-table td { padding:10px 12px; text-align:left; border-bottom:1px solid var(--line); vertical-align:top; }
    .batch-table th { background:var(--panel2); color:var(--muted); font-size:12px; text-transform:uppercase; letter-spacing:.04em; }
    .batch-table tr:last-child td { border-bottom:0; }
    .batch-table .batch-file { max-width:260px; overflow-wrap:anywhere; }
    .batch-table .batch-summary { max-width:320px; overflow-wrap:anywhere; }
    .score-visual { display:flex; align-items:center; gap:14px; margin:16px 0 7px; }
    .score-ring { --score:0; position:relative; display:grid; place-items:center; width:94px; height:94px; flex:0 0 94px; border-radius:50%; background:conic-gradient(var(--accent) calc(var(--score) * 1%),#24364e 0); box-shadow:0 9px 28px rgba(0,0,0,.22); }
    .score-ring::before { content:""; position:absolute; inset:8px; border-radius:50%; background:#0d1a2b; }
    .score-number { position:relative; z-index:1; text-align:center; font-size:24px; font-weight:900; letter-spacing:-.04em; }
    .score-number small { display:block; margin-top:-2px; color:var(--muted); font-size:10px; font-weight:700; letter-spacing:0; }
    .score-copy strong { display:block; margin-bottom:5px; font-size:15px; }
    .score-copy span { display:block; color:var(--muted); font-size:12px; line-height:1.45; }
    .speaker-actions { margin-top:12px; padding-top:11px; border-top:1px dashed var(--line); }
    .sa-buttons { display:flex; gap:8px; flex-wrap:wrap; }
    .speaker-actions button { padding:6px 12px; font-size:12.5px; border:1px solid var(--line-strong); border-radius:9px; background:var(--panel2); color:var(--text); cursor:pointer; }
    .speaker-actions button:hover { border-color:var(--accent); }
    .speaker-actions button.primary { border-color:var(--accent); background:rgba(73,189,255,.12); color:var(--accent); font-weight:800; }
    .sa-panel { display:flex; gap:8px; align-items:center; flex-wrap:wrap; margin-top:9px; padding:9px; border:1px solid var(--line); border-radius:10px; background:rgba(7,18,32,.4); }
    .sa-panel[hidden] { display:none; }
    .sa-panel input,.sa-panel select { flex:1 1 210px; }
    .sa-candidates { display:grid; gap:6px; width:100%; }
    .sa-cand { display:flex; gap:8px; align-items:center; justify-content:space-between; padding:6px 9px; border:1px solid var(--line); border-radius:8px; background:#091625; font-size:12.5px; overflow-wrap:anywhere; }
    .sa-cand strong { color:var(--accent); }
    .sa-status { width:100%; font-size:12.5px; line-height:1.5; }
    .sa-status.good { color:#7ee2a8; }
    .sa-status.bad { color:#ff9c9c; }
    .batch-row-speakers { margin-bottom:10px; padding:10px; border:1px solid var(--line); border-radius:10px; background:rgba(9,22,37,.55); }
    .batch-row-title { margin:0 0 4px; font-size:13px; font-weight:800; }
    @media(max-width:850px){ .sources{grid-template-columns:1fr 1fr} .batch-table .batch-file{max-width:160px} }
    @media(max-width:590px){ .sources{grid-template-columns:1fr} }
"""
