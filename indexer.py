#!/usr/bin/env python3
"""Local-first investor data-room indexer. Offline, no network, no telemetry."""
from __future__ import annotations

import argparse, csv, html, json, logging, re, sys, zipfile, xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Callable

import taxonomy as tax
import redaction as redact
import watermark as stamp
import vdr

logging.getLogger("pypdf").setLevel(logging.ERROR)

# Local version only. The app never checks a server for updates.
APP_VERSION = "3.5.0"

SUPPORTED = {".pdf", ".xlsx", ".xls", ".csv", ".pptx", ".docx"}
DEFAULT_RESTRICTED = ["confidential", "privileged", "draft", "internal", "NDA"]
ACTIVE_TAXONOMY = tax.load_preset(tax.DEFAULT_PRESET)
DD_SECTIONS = tax.sections_map(ACTIVE_TAXONOMY)


def apply_taxonomy(taxonomy: dict) -> None:
    """Install the taxonomy used by the next index run."""
    global ACTIVE_TAXONOMY, DD_SECTIONS
    ACTIVE_TAXONOMY = taxonomy
    DD_SECTIONS = tax.sections_map(taxonomy)
UNREADABLE = "Unreadable / Encrypted"
ProgressCb = Callable[[int, int, str], None]

# Institutional offline dashboard template (placeholders: __DATA_JS__, __DEEP_SRC__).
_DASHBOARD_HTML = r"""<!DOCTYPE html>
<html lang="en"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="icon" href="data:,">
<title>Data-Room Index</title>
<style>
:root{
  --bg:#f4f6f9;--panel:#fff;--ink:#0f172a;--muted:#64748b;--line:#e2e8f0;
  --navy:#0b1f33;--navy2:#16324f;--accent:#1d4ed8;--ok:#166534;--okbg:#dcfce7;
  --bad:#991b1b;--badbg:#fee2e2;--warn:#92400e;--warnbg:#fef3c7;--chip:#eef2f7;
  --drawer:#fff;--shadow:0 10px 30px rgba(15,23,42,.12);--mark:#fde68a;
}
html[data-theme="dark"]{
  --bg:#0b1220;--panel:#111827;--ink:#e5e7eb;--muted:#94a3b8;--line:#1f2937;
  --navy:#020617;--navy2:#0f172a;--accent:#60a5fa;--ok:#86efac;--okbg:#14532d;
  --bad:#fca5a5;--badbg:#7f1d1d;--warn:#fcd34d;--warnbg:#78350f;--chip:#1f2937;
  --drawer:#0f172a;--shadow:0 10px 30px rgba(0,0,0,.45);--mark:#854d0e;
}
*{box-sizing:border-box}
html,body{max-width:100%;overflow-x:hidden}
body{margin:0;font:14px/1.45 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;background:var(--bg);color:var(--ink)}
button,input{font:inherit}
.top{background:linear-gradient(135deg,var(--navy),var(--navy2));color:#fff;padding:16px 20px;display:flex;gap:16px;flex-wrap:wrap;align-items:center;justify-content:space-between}
.top h1{margin:0;font-size:1.25rem;letter-spacing:.02em}
.top .meta{display:flex;gap:8px;flex-wrap:wrap;font-size:12px;opacity:.95}
.pill{background:rgba(255,255,255,.12);padding:4px 10px;border-radius:999px}
.actions{display:flex;gap:8px;flex-wrap:wrap}
.btn{border:1px solid rgba(255,255,255,.25);background:rgba(255,255,255,.08);color:#fff;border-radius:8px;padding:8px 12px;cursor:pointer}
.btn:hover{background:rgba(255,255,255,.16)}
.layout{display:grid;grid-template-columns:minmax(200px,240px) minmax(0,1fr);gap:0;min-height:calc(100vh - 72px);max-width:100%}
.side{background:var(--panel);border-right:1px solid var(--line);padding:14px;overflow:auto;min-width:0}
.side h2{margin:0 0 10px;font-size:12px;text-transform:uppercase;letter-spacing:.08em;color:var(--muted)}
.tree button{display:flex;justify-content:space-between;width:100%;text-align:left;border:0;background:transparent;color:var(--ink);padding:8px 10px;border-radius:8px;cursor:pointer;margin-bottom:4px}
.tree button:hover,.tree button.on{background:var(--chip)}
.main{padding:16px 18px 40px;overflow:auto;min-width:0;max-width:100%}
.score{display:grid;grid-template-columns:repeat(auto-fit,minmax(168px,1fr));gap:8px;margin-bottom:14px}
.card{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:10px;cursor:pointer;box-shadow:var(--shadow);min-width:0}
.card h3{margin:0 0 6px;font-size:12px;line-height:1.3;overflow-wrap:anywhere}
.card .st{font-size:12px;font-weight:700}
.card .src{font-size:11px;color:var(--muted);margin-top:4px}
.bar{height:6px;background:var(--chip);border-radius:999px;overflow:hidden;margin-top:8px}
.bar>i{display:block;height:100%;background:var(--accent)}
.tools{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:12px 0}
#q{flex:1;min-width:200px;max-width:420px;padding:10px 12px;border:1px solid var(--line);border-radius:10px;background:var(--panel);color:var(--ink)}
.toggle,.chip{padding:8px 12px;border:1px solid var(--line);background:var(--panel);color:var(--ink);border-radius:999px;cursor:pointer}
.toggle.on,.chip.on{background:var(--navy2);color:#fff;border-color:var(--navy2)}
.chips{display:flex;flex-wrap:wrap;gap:6px;margin-bottom:10px}
.notice{background:var(--warnbg);color:var(--warn);border:1px solid var(--line);border-radius:10px;padding:10px 12px;margin:0 0 12px;font-size:13px}
.table-wrap{background:var(--panel);border:1px solid var(--line);border-radius:12px;overflow:auto;box-shadow:var(--shadow);max-width:100%}
table{width:100%;border-collapse:collapse}
th,td{padding:10px 12px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top;overflow-wrap:anywhere}
th{cursor:pointer;background:var(--chip);position:sticky;top:0;white-space:nowrap}
tr.data:hover{background:rgba(29,78,216,.06);cursor:pointer}
tr.hide,tr.snippet-row.hide{display:none}
.badge{display:inline-block;padding:2px 8px;border-radius:999px;font-size:12px;font-weight:700}
.pass{background:var(--okbg);color:var(--ok)}.fail{background:var(--badbg);color:var(--bad)}
.miss{background:var(--warnbg);color:var(--warn)}.ok{background:var(--okbg);color:var(--ok)}
.snippet-row td{background:var(--chip);font-size:13px;color:var(--muted)}
mark{background:var(--mark);color:inherit;padding:0 2px;border-radius:2px}
.drawer-bg{position:fixed;inset:0;background:rgba(15,23,42,.35);opacity:0;pointer-events:none;transition:.2s}
.drawer-bg.on{opacity:1;pointer-events:auto}
.drawer{position:fixed;top:0;right:0;width:min(420px,100%);height:100%;background:var(--drawer);border-left:1px solid var(--line);
  box-shadow:var(--shadow);transform:translateX(100%);transition:.2s;padding:18px;overflow:auto;z-index:5}
.drawer.on{transform:translateX(0)}
.drawer h2{margin:0 0 8px;font-size:1.05rem;overflow-wrap:anywhere}
.drawer .k{color:var(--muted);font-size:12px;margin-top:12px}
.drawer div{overflow-wrap:anywhere;word-break:break-word}
.drawer pre{white-space:pre-wrap;word-break:break-word;background:var(--chip);padding:10px;border-radius:8px;font-size:12px;max-height:40vh;overflow:auto}
@media (max-width:700px){
  .layout{grid-template-columns:1fr}
  .side{border-right:0;border-bottom:1px solid var(--line)}
  .tree{display:flex;flex-wrap:nowrap;gap:6px;overflow-x:auto;padding-bottom:4px}
  .tree button{width:auto;white-space:nowrap;flex:0 0 auto}
  .score{grid-template-columns:repeat(2,minmax(0,1fr))}
  .card h3{font-size:11px}
}
@media print{
  .top .actions,.side,.tools,.chips,.drawer,.drawer-bg,#themeBtn,#exportBtn,#printBtn,#deepToggle{display:none!important}
  .layout{display:block}.table-wrap{box-shadow:none;border:0}body{background:#fff;color:#000}
}
</style></head><body>
<header class="top">
  <div>
    <h1>Investor Data-Room Index</h1>
    <div class="meta" id="topMeta"></div>
  </div>
  <div class="actions">
    <button class="btn" id="themeBtn" type="button">Light / Dark</button>
    <button class="btn" id="exportBtn" type="button">Export CSV</button>
    <button class="btn" id="docxBtn" type="button">Export DOCX</button>
    <button class="btn" id="pptxBtn" type="button">Export PPTX</button>
    <button class="btn" id="printBtn" type="button">Print / Save PDF</button>
  </div>
</header>
<div class="layout">
  <aside class="side">
    <h2>Folders</h2>
    <div class="tree" id="tree"></div>
  </aside>
  <section class="main">
    <div class="score" id="score"></div>
    <div class="notice" id="piiNotice" hidden></div>
    <div class="tools">
      <input id="q" type="search" placeholder="Filter rows...">
      <button type="button" id="deepToggle" class="toggle" aria-pressed="false" hidden>Search inside documents</button>
    </div>
    <div class="chips" id="chips"></div>
    <div class="table-wrap">
      <table id="t"><thead><tr>
        <th data-col="0">Index #</th><th data-col="1">Title</th><th data-col="2">Type</th>
        <th data-col="3">Count</th><th data-col="4">Modified</th><th data-col="5">Summary</th>
        <th data-col="6">Filename Check</th>
        <th data-col="7" id="batesHead" hidden>Bates Range</th>
        <th data-col="8" id="vdrHead" hidden>Normalized VDR Path</th>
      </tr></thead><tbody id="tbody"></tbody></table>
    </div>
  </section>
</div>
<div class="drawer-bg" id="drawerBg"></div>
<aside class="drawer" id="drawer" aria-live="polite"></aside>
__DEEP_SRC__
<script>__DATA_JS__</script>
<script>
(function(){
const D=window.DATAROOM_DATA||{rows:[],dd:[],folders:{},missing:[]};
const IDX=(typeof window.DATAROOM_SEARCH_INDEX==='object'&&window.DATAROOM_SEARCH_INDEX)||{};
const tbody=document.getElementById('tbody'), q=document.getElementById('q');
const deepBtn=document.getElementById('deepToggle');
let deepOn=false, sortCol=0, asc=true;
let folderFilter='ALL', chipFilter='all', ddFilter='';
const state={};

function esc(s){return String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}
function snip(text,term){const i=text.toLowerCase().indexOf(term); if(i<0)return '';
  const a=Math.max(0,i-48), b=Math.min(text.length,i+term.length+64);
  const mid=text.slice(i,i+term.length);
  return (a>0?'...':'')+esc(text.slice(a,i))+'<mark>'+esc(mid)+'</mark>'+esc(text.slice(i+term.length,b))+(b<text.length?'...':'');}
function statusLabel(r){return r.status==='PASS'? 'PASS' : ('FAIL ('+ (r.matched||[]).join(', ') +')');}
function badgeClass(r){return r.status==='PASS'?'pass':'fail';}

function renderMeta(){
  const m=document.getElementById('topMeta');
  m.innerHTML=[
    '<span class="pill">Files: '+D.rows.length+'</span>',
    '<span class="pill">DD present: '+D.present+'/'+(D.dd_total||D.dd.length)+'</span>',
    D.taxonomy?'<span class="pill">'+esc(D.taxonomy)+'</span>':'',
    '<span class="pill">Filename FAIL: '+D.fails+'</span>',
    '<span class="pill">Generated: '+esc(D.generated)+'</span>',
    '<span class="pill">Version: '+esc(D.version||'')+'</span>',
    D.deep?'<span class="pill">Deep index: on</span>':'',
    D.pii_audit?('<span class="pill">Confidential / PII hits: '+(D.pii_hits||0)+'</span>'):'',
    D.bates_range?('<span class="pill">Bates: '+esc(D.bates_range)+'</span>'):'',
    D.stamped_count?('<span class="pill">Stamped: '+D.stamped_count+'</span>'):'',
    D.vdr_count?('<span class="pill">VDR files: '+D.vdr_count+'</span>'):''
  ].join('');
  const batesHead=document.getElementById('batesHead');
  const vdrHead=document.getElementById('vdrHead');
  if(batesHead) batesHead.hidden=!D.bates;
  if(vdrHead) vdrHead.hidden=!D.vdr;
  if(D.deep) deepBtn.hidden=false;
}

function renderScore(){
  const el=document.getElementById('score');
  el.innerHTML=D.dd.map(s=>{
    const ok=s.present; const pct=ok?100:0;
    return '<div class="card" data-dd="'+esc(s.section)+'"><h3>'+esc(s.section)+'</h3>'+
      '<div class="st"><span class="badge '+(ok?'ok':'miss')+'">'+(ok?'PRESENT':'MISSING')+'</span></div>'+
      '<div class="src">'+(ok?(s.count+' file(s) - '+esc(s.source)):'Absent')+(s.secondary?(' - '+s.secondary+' cross-topic'):'')+'</div>'+
      '<div class="bar"><i style="width:'+pct+'%"></i></div></div>';
  }).join('');
  el.querySelectorAll('.card').forEach(c=>c.onclick=()=>{
    ddFilter = ddFilter===c.dataset.dd ? '' : c.dataset.dd;
    renderChipActive();
    applyFilter();
  });
}

function renderTree(){
  const el=document.getElementById('tree');
  const items=[['ALL','All Files', D.rows.length]].concat(Object.entries(D.folders).map(([k,v])=>[k,k,v]));
  el.innerHTML=items.map(([id,label,n])=>'<button type="button" data-folder="'+esc(id)+'"><span>'+esc(label)+'</span><span>'+n+'</span></button>').join('');
  el.querySelectorAll('button').forEach(b=>b.onclick=()=>{folderFilter=b.dataset.folder; renderTreeActive(); applyFilter();});
  renderTreeActive();
}
function renderTreeActive(){
  document.querySelectorAll('#tree button').forEach(b=>b.classList.toggle('on', b.dataset.folder===folderFilter));
}

function renderChips(){
  const types=['PDF','XLSX','DOCX','PPTX','CSV','XLS'];
  const chips=[['all','All'],['fails','Filename Fails'],['scanned','Scanned / No Text']].concat(types.map(t=>[t,t]));
  if(D.pii_audit) chips.splice(3,0,['pii','Confidential / PII']);
  if(D.bates) chips.splice(3,0,['bates','Has Bates']);
  if(D.vdr) chips.splice(3,0,['vdr','VDR mapped']);
  (D.dd||[]).forEach(s=>chips.push(['dd:'+s.section, s.section]));
  const el=document.getElementById('chips');
  el.innerHTML=chips.map(([id,label])=>'<button type="button" class="chip" data-chip="'+esc(id)+'">'+esc(label)+'</button>').join('');
  el.querySelectorAll('.chip').forEach(c=>c.onclick=()=>{
    const id=c.dataset.chip;
    if(id.indexOf('dd:')===0){
      const name=id.slice(3);
      ddFilter = ddFilter===name ? '' : name;
      chipFilter='all';
    }else{
      chipFilter=id;
    }
    renderChipActive(); applyFilter();
  });
  renderChipActive();
}
function renderChipActive(){
  document.querySelectorAll('.chip').forEach(c=>{
    const id=c.dataset.chip||'';
    const on = id.indexOf('dd:')===0 ? ddFilter===id.slice(3) : (chipFilter===id && !ddFilter);
    c.classList.toggle('on', on);
  });
}

function buildRows(){
  tbody.innerHTML=D.rows.map(r=>{
    const st=statusLabel(r);
    const extra=(D.bates?('<td data-v="'+esc((r.bates_range||'').toLowerCase())+'">'+(r.bates_range?('<span class="badge ok">'+esc(r.bates_range)+'</span>'):'')+'</td>'):'')+
      (D.vdr?('<td data-v="'+esc((r.vdr_path||'').toLowerCase())+'">'+esc(r.vdr_path||'')+'</td>'):'');
    const cols=7+(D.bates?1:0)+(D.vdr?1:0);
    return '<tr class="data" data-index="'+esc(r.index)+'" data-folder="'+esc(r.folder)+'" data-ftype="'+esc(r.ftype)+'" data-status="'+esc(r.status)+'" data-scanned="'+(r.scanned?'1':'0')+'" data-pii="'+(r.pii_flagged?'1':'0')+'" data-bates="'+(r.bates_range?'1':'0')+'" data-vdr="'+(r.vdr_path?'1':'0')+'" data-dd="'+esc((r.dd_tags||[]).map(t=>t.section).join('|'))+'">'+
      '<td data-v="'+esc(r.index)+'">'+esc(r.index)+'</td>'+
      '<td data-v="'+esc(r.title.toLowerCase())+'" title="'+esc(r.rel)+'">'+esc(r.title)+'</td>'+
      '<td data-v="'+esc(r.ftype)+'">'+esc(r.ftype)+'</td>'+
      '<td data-v="'+esc(r.count)+'">'+esc(r.count)+'</td>'+
      '<td data-v="'+esc(r.modified)+'">'+esc(r.modified)+'</td>'+
      '<td data-v="'+esc((r.summary||'').toLowerCase())+'">'+esc(r.summary)+'</td>'+
      '<td data-v="'+esc(st.toLowerCase())+'"><span class="badge '+badgeClass(r)+'">'+esc(st)+'</span></td>'+
      extra+'</tr>'+
      '<tr class="snippet-row" data-for="'+esc(r.index)+'" hidden><td colspan="'+cols+'" class="snip"></td></tr>';
  }).join('');
  tbody.querySelectorAll('tr.data').forEach(tr=>tr.onclick=()=>openDrawer(tr.dataset.index));
}

function rowVisible(tr){
  if(folderFilter!=='ALL' && tr.dataset.folder!==folderFilter) return false;
  if(chipFilter==='fails' && tr.dataset.status!=='FAIL') return false;
  if(chipFilter==='scanned' && tr.dataset.scanned!=='1') return false;
  if(chipFilter==='pii' && tr.dataset.pii!=='1') return false;
  if(chipFilter==='bates' && tr.dataset.bates!=='1') return false;
  if(chipFilter==='vdr' && tr.dataset.vdr!=='1') return false;
  if(['PDF','XLSX','DOCX','PPTX','CSV','XLS'].includes(chipFilter) && tr.dataset.ftype!==chipFilter) return false;
  if(ddFilter && !(tr.dataset.dd||'').split('|').includes(ddFilter)) return false;
  const term=q.value.trim().toLowerCase();
  if(!term) return true;
  if(deepOn && D.deep){
    const entry=IDX[tr.dataset.index]; const hay=(entry&&entry.text)||'';
    return hay.toLowerCase().includes(term);
  }
  return tr.innerText.toLowerCase().includes(term);
}

function applyFilter(){
  const term=q.value.trim().toLowerCase();
  tbody.querySelectorAll('tr.data').forEach(tr=>{
    const show=rowVisible(tr);
    tr.classList.toggle('hide', !show);
    const sn=tbody.querySelector('tr.snippet-row[data-for="'+tr.dataset.index+'"]');
    if(!sn) return;
    let html='';
    if(show && deepOn && term && D.deep){
      const entry=IDX[tr.dataset.index]; html=snip((entry&&entry.text)||'', term);
    }
    sn.hidden=!(show && deepOn && html);
    sn.querySelector('.snip').innerHTML=html;
    sn.classList.toggle('hide', sn.hidden);
  });
}

function openDrawer(idx){
  const r=D.rows.find(x=>x.index===idx); if(!r) return;
  const entry=IDX[idx]; const text=(entry&&entry.text)||'';
    const tags=(r.dd_tags||[]).map(t=>t.section+' ('+t.via.join(' + ')+(t.role&&t.role!=='match'?(', '+t.role):'')+')').join(', ') || 'None';
  document.getElementById('drawer').innerHTML=
    '<button class="chip" id="closeDrawer" type="button">Close</button>'+
    '<h2>'+esc(r.title)+'</h2>'+
    '<div class="k">Index</div><div>'+esc(r.index)+'</div>'+
    '<div class="k">Relative path</div><div>'+esc(r.rel)+'</div>'+
    '<div class="k">Type / Count</div><div>'+esc(r.ftype)+' - '+esc(r.count)+'</div>'+
    '<div class="k">Modified</div><div>'+esc(r.modified)+'</div>'+
    '<div class="k">Filename check</div><div><span class="badge '+badgeClass(r)+'">'+esc(statusLabel(r))+'</span></div>'+
    '<div class="k">Primary section</div><div>'+esc(r.dd_primary||'None')+'</div>'+
    '<div class="k">Secondary tags</div><div>'+esc((r.dd_secondary||[]).join(', ')||'None')+'</div>'+
    '<div class="k">DD tags</div><div>'+esc(tags)+'</div>'+
    '<div class="k">Summary</div><div>'+esc(r.summary)+'</div>'+
    (D.pii_audit?('<div class="k">Confidential / PII</div><div>'+esc(r.pii_summary||'None')+'</div>'):'')+
    (D.bates?('<div class="k">Bates Range</div><div>'+esc(r.bates_range||'None')+'</div>'):'')+
    (D.vdr?('<div class="k">Normalized VDR Path</div><div>'+esc(r.vdr_path||'None')+'</div>'):'')+
    (r.stamp_status?('<div class="k">Stamp status</div><div>'+esc(r.stamp_status)+'</div>'):'')+
    (D.deep?('<div class="k">Extracted text preview</div><pre>'+esc(text.slice(0,4000) || '(no extractable text)')+'</pre>'):'');
  document.getElementById('drawer').classList.add('on');
  document.getElementById('drawerBg').classList.add('on');
  document.getElementById('closeDrawer').onclick=closeDrawer;
}
function closeDrawer(){document.getElementById('drawer').classList.remove('on');document.getElementById('drawerBg').classList.remove('on');}
document.getElementById('drawerBg').onclick=closeDrawer;

document.getElementById('t').tHead.onclick=e=>{
  const th=e.target.closest('th'); if(!th) return;
  const col=+th.dataset.col; asc = sortCol===col ? !asc : true; sortCol=col;
  const pairs=[];
  [...tbody.querySelectorAll('tr.data')].forEach(r=>{
    const sn=tbody.querySelector('tr.snippet-row[data-for="'+r.dataset.index+'"]');
    pairs.push([r,sn]);
  });
  pairs.sort((a,b)=>{
    const av=a[0].cells[col].dataset.v||'', bv=b[0].cells[col].dataset.v||'';
    return asc? av.localeCompare(bv,undefined,{numeric:true}) : bv.localeCompare(av,undefined,{numeric:true});
  });
  pairs.forEach(([r,sn])=>{tbody.appendChild(r); if(sn) tbody.appendChild(sn);});
};

q.oninput=applyFilter;
if(deepBtn){deepBtn.onclick=()=>{deepOn=!deepOn; deepBtn.classList.toggle('on',deepOn); deepBtn.setAttribute('aria-pressed', deepOn?'true':'false'); applyFilter();};}

document.getElementById('themeBtn').onclick=()=>{
  const cur=document.documentElement.getAttribute('data-theme')==='dark'?'dark':'light';
  const next=cur==='dark'?'light':'dark';
  document.documentElement.setAttribute('data-theme', next);
  try{localStorage.setItem('dataroom_theme', next);}catch(e){}
};
try{const saved=localStorage.getItem('dataroom_theme'); if(saved) document.documentElement.setAttribute('data-theme', saved);}catch(e){}

function exportOffice(fmt){
  const offline='Export DOCX or PPTX from the Data-Room Indexer app, or run: python3 indexer.py <folder> --out <out> --export-docx --export-pptx';
  if(location.protocol==='file:'){ alert(offline); return; }
  fetch('/api/export',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({format:fmt})})
    .then(r=>r.json().then(j=>({ok:r.ok,j:j})))
    .then(res=>{
      if(!res.ok){ alert((res.j&&res.j.error)||'Export failed'); return; }
      (res.j.files||[]).forEach(name=>{
        const a=document.createElement('a');
        a.href='/view/'+encodeURIComponent(name);
        a.download=name;
        document.body.appendChild(a); a.click(); a.remove();
      });
      if(res.j.errors&&res.j.errors.length) alert(res.j.errors.join('\n'));
    })
    .catch(()=>alert(offline));
}
document.getElementById('docxBtn').onclick=()=>exportOffice('docx');
document.getElementById('pptxBtn').onclick=()=>exportOffice('pptx');
document.getElementById('printBtn').onclick=()=>window.print();
document.getElementById('exportBtn').onclick=()=>{
  const visible=[...tbody.querySelectorAll('tr.data')].filter(r=>!r.classList.contains('hide'));
  const lines=[['Index','Title','Type','Count','Modified','Summary','Filename Check','Primary Section','Secondary Tags','Path','Bates Range','Normalized VDR Path'].map(x=>'"'+x+'"').join(',')];
  visible.forEach(tr=>{
    const r=D.rows.find(x=>x.index===tr.dataset.index); if(!r) return;
    const cells=[r.index,r.title,r.ftype,r.count,r.modified,r.summary,statusLabel(r),r.dd_primary||'',(r.dd_secondary||[]).join('; '),r.rel,r.bates_range||'',r.vdr_path||'']
      .map(v=>'"'+String(v).replace(/"/g,'""')+'"');
    lines.push(cells.join(','));
  });
  const blob=new Blob([lines.join('\n')],{type:'text/csv'});
  const a=document.createElement('a'); a.href=URL.createObjectURL(blob); a.download='dataroom_filtered.csv'; a.click();
  URL.revokeObjectURL(a.href);
};

if(D.pii_audit){
  const notice=document.getElementById('piiNotice');
  notice.hidden=false;
  notice.textContent=D.pii_notice||'Automated redaction should be paired with a quick human check of the redaction log, especially for logos or handwriting.';
}
renderMeta(); renderScore(); renderTree(); renderChips(); buildRows(); applyFilter();
})();
</script>
</body></html>
"""


def title_of(path: Path) -> str:
    return path.stem.replace("_", " ").replace("-", " ").strip()


def _plain(text: str) -> str:
    """Replace dash punctuation with ASCII hyphens in generated text."""
    if not text:
        return ""
    return (
        text.replace("\u2014", "-")
        .replace("\u2013", "-")
        .replace("\u2011", "-")
        .replace("\u2212", "-")
    )


def one_line(text: str, fallback: str) -> str:
    for line in (text or "").splitlines():
        line = re.sub(r"\s+", " ", line).strip()
        if len(line) >= 3:
            return _plain(line[:140])
    return _plain(fallback[:140])


def restricted_check(name: str, terms: list[str]) -> tuple[str, list[str]]:
    lower = name.lower()
    hits = [t for t in terms if t.lower() in lower]
    return ("FAIL" if hits else "PASS", hits)


def collect_files(src: Path, out: Path) -> list[Path]:
    out_r, found = out.resolve(), []
    for p in sorted(src.rglob("*")):
        if not p.is_file() or p.suffix.lower() not in SUPPORTED:
            continue
        if any(part.startswith(".") for part in p.relative_to(src).parts):
            continue
        try:
            p.resolve().relative_to(out_r)
            continue
        except ValueError:
            found.append(p)
    return found


def number_files(src: Path, files: list[Path]) -> list[tuple[str, Path]]:
    groups: dict[str, list[Path]] = defaultdict(list)
    for f in files:
        rel = f.relative_to(src)
        groups[rel.parts[0] if len(rel.parts) > 1 else "_root"].append(f)
    numbered = []
    for i, top in enumerate(sorted(groups, key=str.lower), 1):
        for j, f in enumerate(sorted(groups[top], key=lambda p: str(p.relative_to(src)).lower()), 1):
            numbered.append((f"{i:02d}.{j:02d}", f))
    return numbered


def _local(tag: str) -> str:
    return tag.split("}")[-1]


def _xml_text(z: zipfile.ZipFile, member: str, tags: tuple[str, ...]) -> str:
    bits = []
    for el in ET.fromstring(z.read(member)).iter():
        if _local(el.tag) in tags and el.text and el.text.strip():
            bits.append(el.text.strip())
    return " ".join(bits)


def _cap(text: str, max_chars: int) -> str:
    text = _plain(re.sub(r"\s+", " ", text or "").strip())
    return text[:max_chars] if max_chars > 0 else text


def _count_label(n: int, singular: str) -> str:
    return f"{n} {singular}" if n == 1 else f"{n} {singular}s"


def _load_shared_strings(z: zipfile.ZipFile) -> list[str]:
    if "xl/sharedStrings.xml" not in z.namelist():
        return []
    out: list[str] = []
    for si in ET.fromstring(z.read("xl/sharedStrings.xml")):
        if _local(si.tag) != "si":
            continue
        parts = [el.text for el in si.iter() if _local(el.tag) == "t" and el.text]
        out.append("".join(parts))
    return out


def _norm_block(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def _dedupe_blocks(blocks: list[tuple[str, bool]]) -> str:
    """Drop repeated sheet titles and identical header rows. Keep body values."""
    seen_headers: set[str] = set()
    out: list[str] = []
    for text, is_header in blocks:
        norm = _norm_block(text)
        if not norm:
            continue
        key = norm.casefold()
        if is_header or key in seen_headers:
            if key in seen_headers:
                continue
            seen_headers.add(key)
        out.append(norm)
    return " ".join(out)


def _covers(rich: str, basic: str) -> bool:
    """True when rich text still contains the meaningful tokens from basic text."""
    basic = _norm_block(basic)
    if not basic:
        return bool(_norm_block(rich))
    words = set(re.findall(r"[A-Za-z0-9]{3,}", basic.lower()))
    hay = (rich or "").lower()
    if not words:
        return basic.lower() in hay
    return all(word in hay for word in words)


def _load_optional(name: str):
    """Import an optional parser. None when it is not installed or fails to import."""
    try:
        return __import__(name)
    except Exception:
        return None


def _cell_value_text(value) -> str:
    if value is None or isinstance(value, bool):
        return ""
    if isinstance(value, float):
        text = str(value)
        if text.endswith(".0"):
            return text[:-2]
        return text
    text = str(value).strip()
    return "" if text.startswith("=") else text


def _xlsx_cell_text(cell, shared: list[str]) -> str:
    """Shared strings, inline strings, numeric values, and cached formula strings."""
    kind = cell.attrib.get("t")
    if kind == "s":
        node = next((ch for ch in cell if _local(ch.tag) == "v"), None)
        if node is None or node.text is None:
            return ""
        try:
            index = int(node.text)
        except ValueError:
            return ""
        if 0 <= index < len(shared):
            return shared[index].strip()
        return ""
    if kind == "inlineStr":
        parts = [el.text.strip() for el in cell.iter()
                 if _local(el.tag) == "t" and el.text and el.text.strip()]
        return " ".join(parts)
    if kind in (None, "n", "str"):
        # t="str" is the cached formula string Excel stored in <v>.
        node = next((ch for ch in cell if _local(ch.tag) == "v"), None)
        if node is not None and node.text and node.text.strip():
            return node.text.strip()
    return ""


def _xlsx_sheet_rows(z: zipfile.ZipFile, member: str, shared: list[str]) -> list[str]:
    """Row-major cell text, including numbers and t='str' cached formulas."""
    rows: list[str] = []
    try:
        root = ET.fromstring(z.read(member))
    except KeyError:
        return rows
    for row in root.iter():
        if _local(row.tag) != "row":
            continue
        cells: list[str] = []
        for cell in list(row):
            if _local(cell.tag) != "c":
                continue
            text = _xlsx_cell_text(cell, shared)
            if text:
                cells.append(text)
        if cells:
            rows.append(" ".join(cells))
    return rows


def _xlsx_sheet_targets(z: zipfile.ZipFile) -> list[tuple[str, str]]:
    """Return (sheet title, worksheet xml path) in workbook order."""
    rels_name = "xl/_rels/workbook.xml.rels"
    rid_to_target: dict[str, str] = {}
    if rels_name in z.namelist():
        for rel in ET.fromstring(z.read(rels_name)):
            if _local(rel.tag) != "Relationship":
                continue
            rid = rel.attrib.get("Id", "")
            target = rel.attrib.get("Target", "")
            if target.startswith("/"):
                target = target.lstrip("/")
                if not target.startswith("xl/"):
                    target = "xl/" + target
            elif not target.startswith("xl/"):
                target = "xl/" + target.lstrip("./")
            rid_to_target[rid] = target
    sheets: list[tuple[str, str]] = []
    if "xl/workbook.xml" in z.namelist():
        for el in ET.fromstring(z.read("xl/workbook.xml")).iter():
            if _local(el.tag) != "sheet":
                continue
            name = el.attrib.get("name", "")
            rid = ""
            for key, value in el.attrib.items():
                if key == "id" or key.endswith("}id"):
                    rid = value
                    break
            target = rid_to_target.get(rid, "")
            if target:
                sheets.append((name, target))
    if sheets:
        return sheets
    names = sorted(n for n in z.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml$", n))
    return [(f"Sheet{i}", name) for i, name in enumerate(names, 1)]


def _xlsx_stdlib(path: Path) -> tuple[str, str, int]:
    """Lean OOXML reader. Returns (summary text, deep text, sheet count)."""
    with zipfile.ZipFile(path) as zf:
        shared = _load_shared_strings(zf)
        targets = _xlsx_sheet_targets(zf)
        summary_blocks: list[tuple[str, bool]] = []
        deep_blocks: list[tuple[str, bool]] = []
        for title, member in targets:
            if title:
                deep_blocks.append((title, True))
            try:
                rows = _xlsx_sheet_rows(zf, member, shared)
            except Exception:
                rows = []
            for i, row in enumerate(rows):
                summary_blocks.append((row, i == 0))
                deep_blocks.append((row, i == 0))
        n_sheets = 0
        if "xl/workbook.xml" in zf.namelist():
            n_sheets = sum(1 for el in ET.fromstring(zf.read("xl/workbook.xml")).iter()
                           if _local(el.tag) == "sheet")
        if not n_sheets:
            n_sheets = len(targets)
    return _dedupe_blocks(summary_blocks), _dedupe_blocks(deep_blocks), n_sheets


def _xlsx_openpyxl(path: Path) -> tuple[str, str, int]:
    """Values, comments, named ranges, and sheet structure via openpyxl."""
    openpyxl = _load_optional("openpyxl")
    if openpyxl is None:
        raise RuntimeError("openpyxl is not installed")
    wb = openpyxl.load_workbook(str(path), data_only=True, read_only=False)
    try:
        summary_blocks: list[tuple[str, bool]] = []
        deep_blocks: list[tuple[str, bool]] = []
        comments: list[str] = []
        for ws in wb.worksheets:
            if ws.title:
                deep_blocks.append((ws.title, True))
            first = True
            for row in ws.iter_rows():
                values: list[str] = []
                for cell in row:
                    text = _cell_value_text(cell.value)
                    if text:
                        values.append(text)
                    comment = getattr(cell, "comment", None)
                    if comment is not None:
                        ctext = _norm_block(getattr(comment, "text", "") or "")
                        if ctext:
                            comments.append(ctext)
                if values:
                    block = " ".join(values)
                    summary_blocks.append((block, first))
                    deep_blocks.append((block, first))
                    first = False
            dim = getattr(ws, "dimensions", "") or ""
            if dim and ws.title:
                deep_blocks.append((f"Structure: {ws.title} {dim}", False))
        for text in comments:
            deep_blocks.append((f"Comment: {text}", False))
        defined = getattr(wb, "defined_names", None)
        if defined is not None:
            try:
                items = list(defined.values())
            except Exception:
                items = []
            for defn in items:
                name = _norm_block(getattr(defn, "name", "") or "")
                attr = _norm_block(getattr(defn, "attr_text", "") or "")
                if name or attr:
                    deep_blocks.append((f"Named range: {name} = {attr}".strip(), False))
        return _dedupe_blocks(summary_blocks), _dedupe_blocks(deep_blocks), len(wb.worksheets)
    finally:
        close = getattr(wb, "close", None)
        if close:
            close()


def _pack_text(summary: str, deep_text: str, count: str, fallback: str,
               deep: bool, max_chars: int) -> tuple[str, str, str]:
    full = _cap(deep_text or summary, max_chars) if deep else ""
    # Summary stays on the readable cell/body text. Deep search keeps the richer text.
    shown = summary or deep_text
    return count, one_line(shown, fallback), full


def _parse_xlsx(path: Path, fallback: str, deep: bool, max_chars: int) -> tuple[str, str, str]:
    rich = None
    if _load_optional("openpyxl") is not None:
        try:
            rich = _xlsx_openpyxl(path)
        except Exception:
            rich = None
    std = None
    if rich is None or not (rich[0] or rich[1]):
        try:
            std = _xlsx_stdlib(path)
        except Exception:
            std = None
    chosen = rich if rich and (rich[0] or rich[1]) else std
    if chosen is None and rich is not None:
        chosen = rich
    if chosen is None:
        return UNREADABLE, UNREADABLE, ""
    summary, deep_text, n_sheets = chosen
    if std and rich and not _covers(deep_text, std[1] or std[0]):
        deep_text = _norm_block(f"{deep_text} {std[1] or std[0]}")
        if not summary:
            summary = std[0]
    return _pack_text(summary, deep_text, _count_label(n_sheets, "sheet"), fallback, deep, max_chars)


def _docx_stdlib(path: Path) -> tuple[int, str]:
    with zipfile.ZipFile(path) as zf:
        root = ET.fromstring(zf.read("word/document.xml"))
        n_p = sum(1 for el in root.iter() if _local(el.tag) == "p")
        text = _xml_text(zf, "word/document.xml", ("t",))
    return n_p, text


def _docx_rich(path: Path) -> tuple[str, str]:
    """Body text for the summary, plus tables and headers/footers for deep search."""
    docx = _load_optional("docx")
    if docx is None:
        raise RuntimeError("python-docx is not installed")
    document = docx.Document(str(path))
    body: list[str] = []
    for para in document.paragraphs:
        text = _norm_block(para.text)
        if text:
            body.append(text)
    extras: list[str] = []
    w_ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    w_p = f"{{{w_ns}}}p"
    w_t = f"{{{w_ns}}}t"
    roots = [document.element]
    seen_roots = [document.element]
    for section in document.sections:
        for attr in (
            "header", "footer", "first_page_header", "first_page_footer",
            "even_page_header", "even_page_footer",
        ):
            part = getattr(section, attr, None)
            element = getattr(part, "_element", None) if part is not None else None
            if element is None or any(element is prev for prev in seen_roots):
                continue
            seen_roots.append(element)
            roots.append(element)
    body_paras = [para._p for para in document.paragraphs]
    for root in roots:
        for paragraph in root.iter(w_p):
            if any(paragraph is prev for prev in body_paras):
                continue
            text = _norm_block("".join((node.text or "") for node in paragraph.iter(w_t)))
            if text:
                extras.append(text)
    body_text = " ".join(body)
    full = " ".join(bit for bit in [body_text, *extras] if bit)
    return body_text, full


def _parse_docx(path: Path, fallback: str, deep: bool, max_chars: int) -> tuple[str, str, str]:
    n_p, std_text = None, ""
    try:
        n_p, std_text = _docx_stdlib(path)
    except Exception:
        n_p, std_text = None, ""
    body, rich_full = "", ""
    if _load_optional("docx") is not None:
        try:
            body, rich_full = _docx_rich(path)
        except Exception:
            body, rich_full = "", ""
    if n_p is None and not (body or rich_full or std_text):
        return UNREADABLE, UNREADABLE, ""
    summary = body or std_text
    deep_text = rich_full or std_text
    if rich_full and std_text and not _covers(rich_full, std_text):
        deep_text = _norm_block(f"{rich_full} {std_text}")
    if not summary:
        summary = std_text
    count = _count_label(n_p or 0, "paragraph")
    return _pack_text(summary, deep_text, count, fallback, deep, max_chars)


def _pypdf_extract(path: Path) -> tuple[str, str, int, bool]:
    """Return (first page, all text, page count, encrypted-unreadable)."""
    from pypdf import PdfReader
    reader = PdfReader(str(path))
    if getattr(reader, "is_encrypted", False):
        try:
            reader.decrypt("")
        except Exception:
            return "", "", 0, True
        if getattr(reader, "is_encrypted", False):
            return "", "", 0, True
    n = len(reader.pages)
    parts = [(reader.pages[i].extract_text() or "") for i in range(n)]
    first = parts[0] if parts else ""
    return first, "\n".join(parts), n, False


def _pdfplumber_extract(path: Path) -> tuple[str, int]:
    """Multi-column text (layout) plus table rows."""
    pdfplumber = _load_optional("pdfplumber")
    if pdfplumber is None:
        raise RuntimeError("pdfplumber is not installed")
    chunks: list[str] = []
    with pdfplumber.open(str(path)) as pdf:
        n = len(pdf.pages)
        for page in pdf.pages:
            raw = page.extract_text(layout=True) or page.extract_text() or ""
            extras: list[str] = []
            try:
                tables = page.extract_tables() or []
            except Exception:
                tables = []
            for table in tables:
                for row in table or []:
                    cells = [_norm_block(str(cell)) for cell in row
                             if cell is not None and _norm_block(str(cell))]
                    if cells:
                        extras.append(" | ".join(cells))
            chunks.append("\n".join(bit for bit in [raw, *extras] if bit))
    return "\n".join(chunks), n


def _parse_pdf(path: Path, fallback: str, deep: bool, max_chars: int) -> tuple[str, str, str]:
    first, all_text, n, unreadable = "", "", None, False
    pypdf_failed = False
    try:
        first, all_text, n, unreadable = _pypdf_extract(path)
    except Exception:
        pypdf_failed = True
        first, all_text, n, unreadable = "", "", None, False
    if unreadable:
        return UNREADABLE, UNREADABLE, ""
    rich, rich_n = "", None
    if _load_optional("pdfplumber") is not None:
        try:
            rich, rich_n = _pdfplumber_extract(path)
        except Exception:
            rich, rich_n = "", None
    if n is None:
        n = rich_n
    if n is None or (pypdf_failed and not (rich or "").strip()):
        return UNREADABLE, UNREADABLE, ""
    combined = all_text
    if (rich or "").strip():
        if _covers(rich, all_text) or not (all_text or "").strip():
            combined = rich
        else:
            combined = (rich + "\n" + all_text).strip()
    label = _count_label(n, "page")
    if deep:
        full = _cap(combined, max_chars)
        if n > 0 and not full.strip():
            return f"{label} (Scanned / No Text)", one_line("", fallback), ""
        return label, one_line(full or first, fallback), full
    summary_src = first if (first or "").strip() else combined
    return label, one_line(summary_src, fallback), ""


def _parse_pptx(path: Path, fallback: str, deep: bool, max_chars: int) -> tuple[str, str, str]:
    with zipfile.ZipFile(path) as zf:
        names = zf.namelist()
        slides = sorted(n for n in names if re.match(r"ppt/slides/slide\d+\.xml$", n))
        if deep:
            notes = sorted(n for n in names if re.match(r"ppt/notesSlides/notesSlide\d+\.xml$", n))
            text = " ".join(
                [_xml_text(zf, slide, ("t",)) for slide in slides]
                + [_xml_text(zf, note, ("t",)) for note in notes]
            )
            full = _cap(text, max_chars)
        else:
            text = _xml_text(zf, slides[0], ("t",)) if slides else ""
            full = ""
    return _count_label(len(slides), "slide"), one_line(text, fallback), full


def parse_file(path: Path, folder_hint: str, deep: bool = False, max_chars: int = 50_000) -> tuple[str, str, str]:
    """Return (count_label, summary, full_text). full_text is '' unless deep. Never raises."""
    ext, fallback = path.suffix.lower(), f"{folder_hint} - {title_of(path)}"
    try:
        if ext == ".pdf":
            return _parse_pdf(path, fallback, deep, max_chars)
        if ext == ".csv":
            with path.open(newline="", encoding="utf-8", errors="replace") as fh:
                rows = list(csv.reader(fh))
            header = ", ".join(rows[0]) if rows else ""
            data_rows = max(0, len(rows) - 1) if rows else 0
            count = f"1 sheet / {_count_label(data_rows, 'row')}"
            full = _cap("\n".join(", ".join(r) for r in rows), max_chars) if deep else ""
            return count, one_line(header, fallback), full
        if ext == ".xls":
            return "N/A (legacy .xls)", one_line("", fallback), ""
        if ext == ".xlsx":
            return _parse_xlsx(path, fallback, deep, max_chars)
        if ext == ".pptx":
            return _parse_pptx(path, fallback, deep, max_chars)
        if ext == ".docx":
            return _parse_docx(path, fallback, deep, max_chars)
    except Exception:
        return UNREADABLE, UNREADABLE, ""
    return UNREADABLE, UNREADABLE, ""

def _norm_match_blob(text: str) -> str:
    """Lowercase and treat _, -, . as word separators for DD matching."""
    return tax.norm_blob(text)


def _kw_hit(blob: str, keyword: str) -> bool:
    """Case-insensitive whole-word/phrase match (alphanumeric boundaries)."""
    return tax.kw_hit(blob, keyword)


def _content_for(rel: str, text_by_rel: dict[str, str] | None) -> str:
    if not text_by_rel:
        return ""
    if rel in text_by_rel:
        return text_by_rel[rel]
    return text_by_rel.get(rel.replace("\\", "/"), "")


def dd_status(files: list[Path], src: Path, text_by_rel: dict[str, str] | None = None
              ) -> dict[str, dict]:
    """Return section hits. Primary mode counts each file once."""
    hits = {k: {"files": [], "via": set(), "secondary": []} for k in DD_SECTIONS}
    multi = ACTIVE_TAXONOMY.get("mode") == "multi"
    for f in files:
        rel = str(f.relative_to(src)).replace("\\", "/")
        classified = tax.classify_document(rel, _content_for(rel, text_by_rel), ACTIVE_TAXONOMY)
        if multi:
            for tag in classified["tags"]:
                info = hits[tag["section"]]
                info["files"].append(f)
                info["via"].update(tag["via"])
            continue
        primary = classified["primary"]
        if primary and primary in hits:
            hits[primary]["files"].append(f)
            for tag in classified["tags"]:
                if tag["section"] == primary:
                    hits[primary]["via"].update(tag["via"])
        for tag in classified["tags"]:
            if tag["role"] == "secondary" and tag["section"] in hits:
                hits[tag["section"]]["secondary"].append(f)
    return hits


def write_dd_report(path: Path, hits: dict[str, dict]) -> list[str]:
    missing = [s for s, info in hits.items() if not info["files"]]
    lines = [
        "Due-Diligence Gap Checklist",
        "=" * 40,
        "",
        "Taxonomy: " + str(ACTIVE_TAXONOMY.get("name") or ""),
        "Missing Sections: " + (", ".join(missing) if missing else "None"),
        "",
    ]
    for section, info in hits.items():
        status = "PRESENT" if info["files"] else "MISSING"
        via = f" - matched via {' + '.join(sorted(info['via']))}" if info["via"] else ""
        lines.append(f"{section}: {status} ({len(info['files'])} file(s)){via}")
        secondary = info.get("secondary") or []
        if secondary:
            lines.append(f"  Cross-topic hits: {len(secondary)} file(s)")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return missing


def write_filename_report(path: Path, rows: list[dict]) -> None:
    fails = sum(1 for r in rows if r["status"] == "FAIL")
    lines = ["Restricted Filename Audit", "=" * 40,
             f"Total: {len(rows)}  PASS: {len(rows) - fails}  FAIL: {fails}", ""]
    for r in rows:
        extra = f" [{', '.join(r['matched'])}]" if r["matched"] else ""
        lines.append(f"{r['status']}{extra}: {r['rel']}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_search_index(path: Path, entries: list[dict]) -> None:
    payload = {e["index"]: {"rel": e["rel"], "text": e["text"]} for e in entries}
    path.write_text(
        "window.DATAROOM_SEARCH_INDEX = " + json.dumps(payload, ensure_ascii=False) + ";\n",
        encoding="utf-8",
    )


def _file_dd_tags(rel: str, content: str = "") -> list[dict]:
    return tax.classify_document(rel, content, ACTIVE_TAXONOMY)["tags"]


def _section_meta(hits: dict) -> list[dict]:
    meta = []
    for section, info in hits.items():
        via = sorted(info["via"])
        if not info["files"]:
            source = ""
        elif via == ["Filename"]:
            source = "Filename"
        elif via == ["Content"]:
            source = "Content"
        else:
            source = "Both"
        meta.append({
            "section": section,
            "present": bool(info["files"]),
            "count": len(info["files"]),
            "secondary": len(info.get("secondary") or []),
            "source": source,
        })
    return meta


def _status_label(row: dict) -> str:
    if row.get("status") == "PASS":
        return "PASS"
    return "FAIL (" + ", ".join(row.get("matched") or []) + ")"


def write_html(path: Path, rows: list[dict], hits: dict[str, dict], missing: list[str],
               ts: str, deep: bool = False, pii_audit: bool = False,
               pii_hits: int = 0, stamp_result: dict | None = None,
               vdr_result: dict | None = None) -> None:
    """Write institutional offline dashboard (file:// safe, no CDN)."""
    fails = sum(1 for r in rows if r["status"] == "FAIL")
    present_n = sum(1 for info in hits.values() if info["files"])
    folders: dict[str, int] = defaultdict(int)
    for r in rows:
        folders[r.get("folder") or "."] += 1
    dd_meta = _section_meta(hits)
    stamp_result = stamp_result or {}
    vdr_result = vdr_result or {}
    payload = {
        "generated": ts, "deep": deep, "fails": fails, "present": present_n,
        "dd_total": len(hits),
        "taxonomy": ACTIVE_TAXONOMY.get("name") or "",
        "version": APP_VERSION,
        "pii_audit": bool(pii_audit),
        "pii_hits": int(pii_hits or 0),
        "pii_notice": redact.HUMAN_CHECK_NOTICE if pii_audit else "",
        "bates": bool(stamp_result.get("bates_prefix")),
        "bates_range": stamp_result.get("bates_range") or "",
        "stamped_count": int(stamp_result.get("stamped_count") or 0),
        "vdr": bool(vdr_result),
        "vdr_count": int(vdr_result.get("normalized_count") or 0),
        "missing": missing, "folders": dict(sorted(folders.items(), key=lambda x: x[0].lower())),
        "dd": dd_meta,
        "rows": [{
            "index": r["index"], "title": r["title"], "rel": r["rel"],
            "folder": r.get("folder") or ".", "ftype": r["ftype"], "count": r["count"],
            "modified": r["modified"], "summary": r["summary"], "status": r["status"],
            "matched": r["matched"], "dd_tags": r.get("dd_tags") or [],
            "dd_primary": r.get("dd_primary") or "",
            "dd_secondary": r.get("dd_secondary") or [],
            "scanned": "Scanned / No Text" in (r["count"] or ""),
            "pii_flagged": bool(r.get("pii_flagged")),
            "pii_summary": r.get("pii_summary") or "",
            "pii_hits": r.get("pii_hits") or 0,
            "bates_range": r.get("bates_range") or "",
            "vdr_path": r.get("vdr_path") or "",
            "stamp_status": r.get("stamp_status") or "",
        } for r in rows],
    }
    data_js = "window.DATAROOM_DATA = " + json.dumps(payload, ensure_ascii=False) + ";"
    deep_src = '<script src="search_index.js"></script>' if deep else ""
    path.write_text(_DASHBOARD_HTML.replace("__DATA_JS__", data_js).replace("__DEEP_SRC__", deep_src),
                    encoding="utf-8")


LAST_RESULT: dict = {}


class OfficeExportError(RuntimeError):
    """A requested Word or PowerPoint export cannot be written."""


def _scanned_rows(rows: list[dict]) -> list[dict]:
    return [r for r in rows if "Scanned / No Text" in (r.get("count") or "")]


def _resolve_export(out: Path, spec: str | Path | None, default_name: str) -> Path | None:
    if spec is None:
        return None
    text = str(spec).strip()
    if text == "":
        return out / default_name
    path = Path(text)
    return path if path.is_absolute() else out / path


def _require_export(kind: str):
    if kind == "docx":
        mod_name, pip_name, ext = "docx", "python-docx", "docx"
    else:
        mod_name, pip_name, ext = "pptx", "python-pptx", "pptx"
    mod = _load_optional(mod_name)
    if mod is None:
        raise OfficeExportError(
            f"{pip_name} is not installed. Install requirements-full.txt to export .{ext} reports."
        )
    return mod


def _metric_pairs(rows: list[dict], hits: dict, missing: list[str], deep: bool) -> list[tuple[str, str]]:
    present = sum(1 for info in hits.values() if info["files"])
    fails = [r for r in rows if r.get("status") == "FAIL"]
    scanned = _scanned_rows(rows)
    missing_label = ", ".join(missing) if missing else "None"
    return [
        ("Files indexed", str(len(rows))),
        ("DD sections present", f"{present}/{len(hits)}"),
        ("Taxonomy", str(ACTIVE_TAXONOMY.get("name") or "")),
        ("Missing sections", missing_label),
        ("Filename convention fails", str(len(fails))),
        ("Scanned / no-text PDFs", str(len(scanned))),
        ("Deep index", "on" if deep else "off"),
        ("Version", APP_VERSION),
    ]


def _restricted_groups(rows: list[dict]) -> list[tuple[str, list[str]]]:
    grouped: dict[str, list[str]] = defaultdict(list)
    for row in rows:
        for term in row.get("matched") or []:
            grouped[term].append(row.get("rel") or "")
    return sorted(grouped.items(), key=lambda item: item[0].lower())


def _docx_cell(cell, text: str, bold: bool = False) -> None:
    cell.text = _plain(str(text))
    if bold:
        for para in cell.paragraphs:
            for run in para.runs:
                run.bold = True


def write_dd_docx(path: Path, *, source: str, generated: str, deep: bool,
                  rows: list[dict], hits: dict, missing: list[str]) -> None:
    """Executive DD readiness summary and numbered index as .docx."""
    _require_export("docx")
    from docx import Document

    doc = Document()
    doc.add_heading("Due Diligence Readiness Summary", level=0)
    doc.add_paragraph(f"Data Room Indexer {APP_VERSION}")
    doc.add_paragraph(f"Source: {_plain(source)}")
    doc.add_paragraph(f"Generated: {_plain(generated)}")
    doc.add_paragraph("Local report. This application does not check for updates and does not use the network.")

    doc.add_heading("Summary Metrics", level=1)
    metrics = _metric_pairs(rows, hits, missing, deep)
    table = doc.add_table(rows=1 + len(metrics), cols=2)
    table.style = "Table Grid"
    _docx_cell(table.rows[0].cells[0], "Metric", bold=True)
    _docx_cell(table.rows[0].cells[1], "Value", bold=True)
    for i, (label, value) in enumerate(metrics, start=1):
        _docx_cell(table.rows[i].cells[0], label)
        _docx_cell(table.rows[i].cells[1], value)

    doc.add_heading("DD Readiness Scorecard", level=1)
    score = _section_meta(hits)
    card = doc.add_table(rows=1 + len(score), cols=4)
    card.style = "Table Grid"
    for col, label in enumerate(("Section", "Status", "Files", "Matched Via")):
        _docx_cell(card.rows[0].cells[col], label, bold=True)
    for i, item in enumerate(score, start=1):
        _docx_cell(card.rows[i].cells[0], item["section"])
        _docx_cell(card.rows[i].cells[1], "PRESENT" if item["present"] else "MISSING")
        _docx_cell(card.rows[i].cells[2], str(item["count"]))
        _docx_cell(card.rows[i].cells[3], item["source"] or "Absent")

    doc.add_heading("Key Audit Flags", level=1)
    fails = [r for r in rows if r.get("status") == "FAIL"]
    doc.add_heading("Filename convention fails", level=2)
    if fails:
        for row in fails:
            doc.add_paragraph(f"{_status_label(row)}: {row.get('rel') or ''}", style="List Bullet")
    else:
        doc.add_paragraph("None.")

    doc.add_heading("Scanned / no-text PDFs", level=2)
    scanned = _scanned_rows(rows)
    if scanned:
        for row in scanned:
            doc.add_paragraph(f"{row.get('rel') or ''} ({row.get('count') or ''})", style="List Bullet")
    else:
        doc.add_paragraph("None.")

    doc.add_heading("Restricted term hits", level=2)
    groups = _restricted_groups(rows)
    if groups:
        for term, paths in groups:
            doc.add_paragraph(f"{term}: {', '.join(paths)}", style="List Bullet")
    else:
        doc.add_paragraph("None.")

    doc.add_heading("Numbered File Index", level=1)
    headers = ["Index", "Title", "Type", "Count", "Modified", "Filename Check", "Path"]
    index = doc.add_table(rows=1 + max(len(rows), 1), cols=len(headers))
    index.style = "Table Grid"
    for col, label in enumerate(headers):
        _docx_cell(index.rows[0].cells[col], label, bold=True)
    if not rows:
        _docx_cell(index.rows[1].cells[0], "None")
    for i, row in enumerate(rows, start=1):
        values = [
            row.get("index") or "", row.get("title") or "", row.get("ftype") or "",
            row.get("count") or "", row.get("modified") or "", _status_label(row),
            row.get("rel") or "",
        ]
        for col, value in enumerate(values):
            _docx_cell(index.rows[i].cells[col], value)

    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(path))


def _pptx_textbox(slide, left, top, width, height, text: str, size: int = 16,
                  bold: bool = False, color=None):
    from pptx.util import Pt
    shape = slide.shapes.add_textbox(left, top, width, height)
    frame = shape.text_frame
    frame.word_wrap = True
    lines = _plain(text).split("\n") if text else [""]
    for i, line in enumerate(lines):
        para = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
        para.text = line
        if para.runs:
            para.runs[0].font.size = Pt(size)
            para.runs[0].font.bold = bold
            if color is not None:
                para.runs[0].font.color.rgb = color
    return shape


def _pptx_blank(prs):
    for layout in prs.slide_layouts:
        if (getattr(layout, "name", "") or "").lower() == "blank":
            return layout
    return prs.slide_layouts[min(6, len(prs.slide_layouts) - 1)]


def write_dd_pptx(path: Path, *, source: str, generated: str, deep: bool,
                  rows: list[dict], hits: dict, missing: list[str]) -> None:
    """Executive DD readiness summary and numbered index as .pptx."""
    _require_export("pptx")
    from pptx import Presentation
    from pptx.util import Inches, Pt
    from pptx.dml.color import RGBColor

    navy = RGBColor(0x0B, 0x1F, 0x33)
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = _pptx_blank(prs)

    title = prs.slides.add_slide(blank)
    _pptx_textbox(title, Inches(0.5), Inches(0.35), Inches(12.3), Inches(0.7),
                  "Due Diligence Readiness Summary", size=32, bold=True, color=navy)
    _pptx_textbox(title, Inches(0.5), Inches(1.15), Inches(12.3), Inches(0.4),
                  f"Data Room Indexer {APP_VERSION}  |  Offline  |  No update check", size=14, color=navy)
    metric_lines = [f"Source: {_plain(source)}", f"Generated: {_plain(generated)}", ""]
    metric_lines.extend(f"{label}: {value}" for label, value in _metric_pairs(rows, hits, missing, deep))
    _pptx_textbox(title, Inches(0.5), Inches(1.7), Inches(12.3), Inches(5.2),
                  "\n".join(metric_lines), size=20)

    card = prs.slides.add_slide(blank)
    _pptx_textbox(card, Inches(0.5), Inches(0.3), Inches(12.3), Inches(0.6),
                  "DD Readiness Scorecard", size=28, bold=True, color=navy)
    score = _section_meta(hits)
    table_shape = card.shapes.add_table(1 + len(score), 4, Inches(0.5), Inches(1.2), Inches(12.3), Inches(4.8))
    table = table_shape.table
    for col, label in enumerate(("Section", "Status", "Files", "Matched Via")):
        table.cell(0, col).text = label
    for i, item in enumerate(score, start=1):
        table.cell(i, 0).text = item["section"]
        table.cell(i, 1).text = "PRESENT" if item["present"] else "MISSING"
        table.cell(i, 2).text = str(item["count"])
        table.cell(i, 3).text = item["source"] or "Absent"
    score_size = 12 if len(score) > 6 else 16
    for cell in table.iter_cells():
        for para in cell.text_frame.paragraphs:
            for run in para.runs:
                run.font.size = Pt(score_size)

    flags = prs.slides.add_slide(blank)
    _pptx_textbox(flags, Inches(0.5), Inches(0.3), Inches(12.3), Inches(0.6),
                  "Key Audit Flags", size=28, bold=True, color=navy)
    fails = [r for r in rows if r.get("status") == "FAIL"]
    scanned = _scanned_rows(rows)
    groups = _restricted_groups(rows)

    def _clip(lines: list[str], limit: int = 8) -> list[str]:
        if len(lines) <= limit:
            return lines or ["None."]
        extra = len(lines) - limit
        return lines[:limit] + [f"+ {extra} more"]

    fail_lines = _clip([f"{_status_label(r)}: {r.get('rel') or ''}" for r in fails])
    scan_lines = _clip([f"{r.get('rel') or ''} ({r.get('count') or ''})" for r in scanned])
    term_lines = _clip([f"{term}: {', '.join(paths)}" for term, paths in groups])
    flag_text = "\n".join([
        "Filename convention fails",
        *fail_lines,
        "",
        "Scanned / no-text PDFs",
        *scan_lines,
        "",
        "Restricted term hits",
        *term_lines,
    ])
    _pptx_textbox(flags, Inches(0.5), Inches(1.1), Inches(12.3), Inches(5.8), flag_text, size=16)

    headers = ["Index", "Title", "Type", "Check", "Path"]
    chunk = 8
    blocks = [rows[i:i + chunk] for i in range(0, len(rows), chunk)] or [[]]
    for block_i, block in enumerate(blocks, start=1):
        slide = prs.slides.add_slide(blank)
        _pptx_textbox(
            slide, Inches(0.5), Inches(0.3), Inches(12.3), Inches(0.55),
            f"Numbered File Index ({block_i}/{len(blocks)})", size=28, bold=True, color=navy,
        )
        shape = slide.shapes.add_table(1 + max(len(block), 1), len(headers),
                                       Inches(0.4), Inches(1.15), Inches(12.5), Inches(5.6))
        grid = shape.table
        for col, label in enumerate(headers):
            grid.cell(0, col).text = label
        if not block:
            grid.cell(1, 0).text = "None"
        for r_i, row in enumerate(block, start=1):
            values = [
                str(row.get("index") or ""),
                str(row.get("title") or ""),
                str(row.get("ftype") or ""),
                _status_label(row),
                str(row.get("rel") or ""),
            ]
            for col, value in enumerate(values):
                grid.cell(r_i, col).text = _plain(value)
        for cell in grid.iter_cells():
            for para in cell.text_frame.paragraphs:
                for run in para.runs:
                    run.font.size = Pt(12)

    path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(path))


def _write_requested_exports(docx_path: Path | None, pptx_path: Path | None, result: dict) -> list[str]:
    problems: list[str] = []
    kwargs = dict(
        source=result["source"], generated=result["generated"], deep=result["deep"],
        rows=result["rows"], hits=result["hits"], missing=result["missing"],
    )
    if docx_path is not None:
        try:
            write_dd_docx(docx_path, **kwargs)
            print(f"Wrote {docx_path}")
        except OfficeExportError as exc:
            print(f"error: {exc}", file=sys.stderr)
            problems.append(str(exc))
    if pptx_path is not None:
        try:
            write_dd_pptx(pptx_path, **kwargs)
            print(f"Wrote {pptx_path}")
        except OfficeExportError as exc:
            print(f"error: {exc}", file=sys.stderr)
            problems.append(str(exc))
    return problems


def run_indexer(
    input_dir: Path,
    out_dir: Path,
    restricted_terms: list[str] | None = None,
    deep: bool = False,
    max_chars: int = 50_000,
    on_progress: ProgressCb | None = None,
    export_docx: str | Path | None = None,
    export_pptx: str | Path | None = None,
    dd_preset: str | None = None,
    dd_config: str | Path | dict | None = None,
    pii_audit: bool = False,
    redact_mode: str | None = None,
    redact_ocr: bool = False,
    confidential_terms: str | list[str] | None = None,
    pii_categories: list[str] | None = None,
    investor_out: str | Path | None = None,
    watermark: str | None = None,
    watermark_bidder: str | None = None,
    watermark_opacity: float = stamp.DEFAULT_OPACITY,
    bates_prefix: str | None = None,
    bates_start: int = stamp.DEFAULT_BATES_START,
    bates_digits: int = stamp.DEFAULT_BATES_DIGITS,
    normalize_vdr: bool = False,
    vdr_out: str | Path | None = None,
) -> int:
    """Index a data-room folder. Returns 0 on success, 1 on error, 2 if an export was requested and failed."""
    global LAST_RESULT
    src, out = Path(input_dir).resolve(), Path(out_dir).resolve()
    if not src.is_dir():
        print(f"error: input_dir not found: {src}", flush=True)
        return 1
    try:
        apply_taxonomy(tax.resolve_taxonomy(dd_preset, dd_config))
    except tax.TaxonomyError as exc:
        print(f"error: {exc}", flush=True)
        return 1
    terms = list(restricted_terms) if restricted_terms is not None else list(DEFAULT_RESTRICTED)
    out.mkdir(parents=True, exist_ok=True)
    files = collect_files(src, out)
    numbered = number_files(src, files)
    rows: list[dict] = []
    text_by_rel: dict[str, str] = {}
    search_entries: list[dict] = []
    total = len(numbered)
    for i, (index, path) in enumerate(numbered, 1):
        rel = str(path.relative_to(src)).replace("\\", "/")
        folder = path.parent.relative_to(src).as_posix() if path.parent != src else "."
        count, summary, full = parse_file(path, folder, deep=deep, max_chars=max_chars)
        status, matched = restricted_check(path.name, terms)
        classified = tax.classify_document(rel, full if deep else "", ACTIVE_TAXONOMY)
        rows.append({
            "index": index, "title": _plain(title_of(path)), "rel": rel, "folder": folder,
            "ftype": path.suffix.upper().lstrip("."), "count": count,
            "modified": datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d %H:%M"),
            "summary": summary, "status": status, "matched": matched,
            "dd_tags": classified["tags"],
            "dd_primary": classified["primary"],
            "dd_secondary": classified["secondary"],
        })
        if deep:
            text_by_rel[rel] = full
            search_entries.append({"index": index, "rel": rel, "text": full})
        if on_progress:
            on_progress(i, total, rel)
    hits = dd_status(files, src, text_by_rel if deep else None)
    ts = datetime.now().strftime("%Y-%m-%d %H:%M")
    pii_result = None
    mode = (redact_mode or "").strip().lower()
    run_pii = bool(pii_audit or mode in {"flag", "redact"})
    if run_pii:
        if mode not in {"flag", "redact"}:
            mode = "flag"
        count_by_rel = {r["rel"]: r["count"] for r in rows}
        pii_result = redact.run_redaction_pass(
            src, out, files, mode=mode, ocr=bool(redact_ocr),
            categories=pii_categories, custom_terms=confidential_terms,
            investor_out=investor_out, count_by_rel=count_by_rel,
        )
        by_rel = pii_result.get("by_rel") or {}
        for row in rows:
            audit = by_rel.get(row["rel"]) or {}
            row["pii_flagged"] = bool(audit.get("flagged"))
            row["pii_summary"] = audit.get("summary") or "None"
            row["pii_hits"] = audit.get("hit_count") or 0
    watermark_text = stamp.resolve_watermark_text(watermark, watermark_bidder)
    opacity = stamp.clamp_opacity(watermark_opacity)
    prefix = (bates_prefix or "").strip()
    stamp_requested = bool(watermark_text or prefix)
    vdr_requested = bool(normalize_vdr)
    stamp_result = None
    vdr_result = None
    investor_dir = None
    skip_rels: set[str] = set()
    redaction_by_rel: dict[str, dict] = {}
    if pii_result:
        for item in pii_result.get("results") or []:
            redaction_by_rel[item["rel"]] = item
            if item.get("quarantine"):
                skip_rels.add(item["rel"])
        if (pii_result.get("mode") or "") == "flag":
            for item in pii_result.get("files") or []:
                if item.get("flagged") or item.get("quarantine"):
                    skip_rels.add(item["rel"])
        if pii_result.get("investor_out"):
            investor_dir = Path(pii_result["investor_out"])
    if stamp_requested:
        if investor_dir is None:
            default_name = "investor_stamped"
            investor_dir = redact._resolve_investor_out(investor_out, out, default_name)
            stamp.prepare_investor_copies(src, files, investor_dir, skip_rels=skip_rels)
        stamp_rels = []
        for path in files:
            rel = str(path.relative_to(src)).replace("\\", "/")
            if rel in skip_rels:
                continue
            if (investor_dir / rel).is_file():
                stamp_rels.append(rel)
        stamp_result = stamp.stamp_investor_tree(
            investor_dir, stamp_rels,
            watermark_text=watermark_text, opacity=opacity,
            bates_prefix=prefix, bates_start=int(bates_start or 1),
            bates_digits=int(bates_digits or 4),
            scrub=True,
        )
        for item in stamp_result.get("quarantined") or []:
            skip_rels.add(item["rel"])
        known = set((stamp_result.get("by_rel") or {}))
        for rel in sorted(skip_rels):
            if rel in known:
                continue
            note = ""
            red = redaction_by_rel.get(rel) or {}
            note = red.get("quarantine") or "Omitted from investor copy."
            extra = {
                "rel": rel, "output_path": "", "page_count": 0,
                "bates_start": "", "bates_end": "", "bates_range": "",
                "watermark": watermark_text, "opacity": opacity if watermark_text else "",
                "status": stamp.QUARANTINED, "sha256": "", "note": note,
            }
            stamp_result["records"].append(extra)
            stamp_result["by_rel"][rel] = extra
            stamp_result["quarantined"].append(extra)
        for row in rows:
            info = (stamp_result.get("by_rel") or {}).get(row["rel"]) or {}
            row["bates_range"] = info.get("bates_range") or ""
            row["stamp_status"] = info.get("status") or ""
        stamp.write_stamp_manifests(out, investor_dir, stamp_result)
        if pii_result is not None and not pii_result.get("investor_out"):
            pii_result["investor_out"] = str(investor_dir)
    elif not stamp_requested:
        for stale_name in ("bates_and_watermark_manifest.csv", "bates_and_watermark_manifest.txt"):
            stale = out / stale_name
            if stale.exists():
                stale.unlink()
    if vdr_requested:
        if not stamp_requested and pii_result is None:
            for row in rows:
                reason = vdr.standalone_quarantine_reason(row)
                if not reason:
                    continue
                rel = row["rel"]
                skip_rels.add(rel)
                redaction_by_rel[rel] = {
                    "rel": rel,
                    "quarantine": reason,
                    "status": "QUARANTINED",
                }
        vdr_dir = vdr.resolve_vdr_out(vdr_out, out)
        source_root = investor_dir if investor_dir is not None else src
        if investor_dir is None and pii_result and (pii_result.get("mode") or "") == "redact":
            source_root = Path(pii_result.get("investor_out") or src)
        vdr_result = vdr.build_vdr_export(
            src=src, rows=rows, taxonomy=ACTIVE_TAXONOMY, dest=vdr_dir,
            source_root=source_root, stamp_by_rel=(stamp_result or {}).get("by_rel") or {},
            redaction_by_rel=redaction_by_rel, skip_rels=skip_rels,
        )
        vdr.write_vdr_mapping(out, vdr_dir, vdr_result)
    else:
        for stale_name in ("vdr_path_mapping.csv", "vdr_path_mapping.txt"):
            stale = out / stale_name
            if stale.exists():
                stale.unlink()
    missing = write_dd_report(out / "dd_gap_checklist.txt", hits)
    write_filename_report(out / "filename_report.txt", rows)
    write_html(
        out / "index.html", rows, hits, missing, ts, deep=deep,
        pii_audit=run_pii, pii_hits=(pii_result or {}).get("hit_count") or 0,
        stamp_result=stamp_result, vdr_result=vdr_result,
    )
    if deep:
        write_search_index(out / "search_index.js", search_entries)
    else:
        stale = out / "search_index.js"
        if stale.exists():
            stale.unlink()
    if not run_pii:
        for stale_name in ("redaction_audit.csv", "redaction_audit.txt"):
            stale = out / stale_name
            if stale.exists():
                stale.unlink()
    LAST_RESULT = {
        "out_dir": str(out), "source": str(src), "generated": ts, "deep": deep,
        "rows": rows, "hits": hits, "missing": missing,
        "taxonomy": ACTIVE_TAXONOMY.get("name") or "",
        "pii": pii_result,
        "stamp": stamp_result,
        "vdr": vdr_result,
        "investor_out": str(investor_dir) if investor_dir else "",
    }
    print(f"Indexed {len(rows)} file(s) -> {out}" + (" [deep]" if deep else ""))
    if pii_result:
        print(f"PII audit: {pii_result.get('flagged_count') or 0} flagged file(s), "
              f"{pii_result.get('hit_count') or 0} hit(s) -> {out / 'redaction_audit.txt'}")
        if pii_result.get("investor_out"):
            print(f"Investor copy: {pii_result['investor_out']}")
        for note in pii_result.get("notes") or []:
            print(note)
    if stamp_result:
        print(
            f"Stamped {stamp_result.get('stamped_count') or 0} file(s)"
            + (f", Bates {stamp_result.get('bates_range')}" if stamp_result.get("bates_range") else "")
            + f" -> {out / 'bates_and_watermark_manifest.txt'}"
        )
        for note in stamp_result.get("notes") or []:
            print(note)
        for item in stamp_result.get("quarantined") or []:
            print(f"Stamp quarantine: {item.get('rel')}: {item.get('note')}")
    if vdr_result:
        print(
            f"Normalized VDR files: {vdr_result.get('normalized_count') or 0} -> {vdr_result.get('dest')}"
        )
    docx_path = _resolve_export(out, export_docx, "dd_readiness.docx")
    pptx_path = _resolve_export(out, export_pptx, "dd_readiness.pptx")
    problems = _write_requested_exports(docx_path, pptx_path, LAST_RESULT)
    return 2 if problems else 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Scan a local investor data-room and build a static index.")
    ap.add_argument("input_dir", type=Path)
    ap.add_argument("--out", type=Path, default=Path("./dataroom_out"))
    ap.add_argument("--restricted-terms", default=",".join(DEFAULT_RESTRICTED),
                    help="Comma-separated filename terms to flag (overrides defaults).")
    ap.add_argument("--deep", action="store_true",
                    help="Full-text extract, content DD matching, and offline search_index.js.")
    ap.add_argument("--max-chars", type=int, default=50_000,
                    help="Per-file text cap when --deep is set (default 50000).")
    ap.add_argument("--export-docx", nargs="?", const="", default=None,
                    help="Write a Due Diligence readiness .docx. Optional path; default <out>/dd_readiness.docx.")
    ap.add_argument("--export-pptx", nargs="?", const="", default=None,
                    help="Write a Due Diligence readiness .pptx. Optional path; default <out>/dd_readiness.pptx.")
    ap.add_argument("--dd-preset", choices=tax.preset_ids(), default=tax.DEFAULT_PRESET,
                    help="DD taxonomy preset. Default mining. Choices: " + ", ".join(tax.preset_ids()) + ".")
    ap.add_argument("--dd-config", type=Path, default=None,
                    help="Custom taxonomy JSON. Overrides --dd-preset when set.")
    ap.add_argument("--pii-audit", action="store_true",
                    help="Scan for confidential terms and PII. Writes redaction_audit.csv and .txt.")
    ap.add_argument("--redact-mode", choices=("flag", "redact"), default=None,
                    help="flag writes the audit and can omit flagged files. redact writes investor_redacted/.")
    ap.add_argument("--redact-ocr", action="store_true",
                    help="Use local Tesseract OCR for scanned or image-only PDF pages.")
    ap.add_argument("--confidential-terms", default="",
                    help="Comma or newline separated custom confidential names and terms.")
    ap.add_argument("--pii-categories", default="",
                    help="Comma-separated categories: email,phone,abn,tfn,bank,custom. Default all.")
    ap.add_argument("--investor-out", type=Path, default=None,
                    help="Investor folder. Flag mode omits flagged files. Redact mode defaults to <out>/investor_redacted.")
    ap.add_argument("--watermark", default=None,
                    help="Diagonal confidentiality watermark text for investor PDF copies.")
    ap.add_argument("--watermark-bidder", default=None,
                    help="Bidder name used to build CONFIDENTIAL - NAME - DATE - DO NOT DISTRIBUTE.")
    ap.add_argument("--watermark-opacity", type=float, default=stamp.DEFAULT_OPACITY,
                    help="Watermark opacity from 0.05 to 0.60. Default 0.18.")
    ap.add_argument("--bates-prefix", default=None,
                    help="Sequential Bates prefix, for example VDR- or GTM-.")
    ap.add_argument("--bates-start", type=int, default=stamp.DEFAULT_BATES_START,
                    help="First Bates number. Default 1.")
    ap.add_argument("--bates-digits", type=int, default=stamp.DEFAULT_BATES_DIGITS,
                    help="Zero-padded Bates width. Default 4.")
    ap.add_argument("--normalize-vdr", action="store_true",
                    help="Write a numbered institutional VDR tree of investor-ready copies.")
    ap.add_argument("--vdr-out", type=Path, default=None,
                    help="VDR export folder. Relative paths resolve from the current directory. Default <out>/investor_vdr.")
    args = ap.parse_args()
    terms = [t.strip() for t in args.restricted_terms.split(",") if t.strip()]
    categories = [t.strip() for t in args.pii_categories.split(",") if t.strip()] or None
    return run_indexer(
        args.input_dir, args.out, terms, deep=args.deep, max_chars=args.max_chars,
        export_docx=args.export_docx, export_pptx=args.export_pptx,
        dd_preset=args.dd_preset, dd_config=args.dd_config,
        pii_audit=args.pii_audit, redact_mode=args.redact_mode, redact_ocr=args.redact_ocr,
        confidential_terms=args.confidential_terms, pii_categories=categories,
        investor_out=args.investor_out,
        watermark=args.watermark, watermark_bidder=args.watermark_bidder,
        watermark_opacity=args.watermark_opacity, bates_prefix=args.bates_prefix,
        bates_start=args.bates_start, bates_digits=args.bates_digits,
        normalize_vdr=args.normalize_vdr, vdr_out=args.vdr_out,
    )


if __name__ == "__main__":
    raise SystemExit(main())
