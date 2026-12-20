#!/usr/bin/env python3
"""Localhost browser app for dataroom_indexer (127.0.0.1 only, offline)."""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import socket
import sys
import threading
import traceback
import webbrowser
from datetime import datetime
from email import message_from_bytes
from email.policy import default as email_default
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse


_DUMMY_STDIO = None


def _dummy_stdio():
    global _DUMMY_STDIO
    if _DUMMY_STDIO is None or _DUMMY_STDIO.closed:
        _DUMMY_STDIO = open(os.devnull, "w", encoding="utf-8", errors="replace")
    return _DUMMY_STDIO


def _ensure_stdio() -> None:
    """Windowed frozen apps set stdout/stderr to None; keep writes from crashing."""
    if sys.stdout is None:
        sys.stdout = _dummy_stdio()
    if sys.stderr is None:
        sys.stderr = _dummy_stdio()


def startup_log_path() -> Path:
    override = (os.environ.get("DATAROOM_INDEXER_LOG") or "").strip()
    if override:
        return Path(override).expanduser()
    if sys.platform.startswith("win"):
        local = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(local) / "DataRoomIndexer" / "startup.log"
    return Path(__file__).resolve().parent / "startup.log"


def write_startup_log(message: str) -> Path:
    path = startup_log_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().isoformat(timespec="seconds")
        with path.open("a", encoding="utf-8") as handle:
            handle.write(f"[{stamp}] {message.rstrip()}\n")
    except OSError:
        pass
    return path


def _safe_print(message: str) -> None:
    _ensure_stdio()
    try:
        print(message, flush=True)
    except Exception:
        write_startup_log(message)


_ensure_stdio()

try:
    import indexer as idx
except Exception:
    write_startup_log("Fatal import error:\n" + traceback.format_exc())
    raise

try:
    idx.redact.configure_tesseract()
except Exception:
    write_startup_log("Tesseract configure failed:\n" + traceback.format_exc())

# PyInstaller one-file support
if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
    BASE_DIR = Path(sys._MEIPASS)  # type: ignore[attr-defined]
    APP_DIR = Path(sys.executable).resolve().parent
else:
    BASE_DIR = Path(__file__).resolve().parent
    APP_DIR = BASE_DIR

RECENT_FILE = APP_DIR / ".dataroom_recent.json"
DEFAULT_PORT = 8765
MAX_UPLOAD_BYTES = 1024 * 1024 * 1024
UPLOAD_LOCK = threading.Lock()
SESSION_DIR: Path | None = None

STATE: dict = {
    "status": "idle",  # idle | running | done | error
    "done": 0,
    "total": 0,
    "current": "",
    "error": None,
    "out_dir": None,
    "input_dir": None,
    "deep": False,
    "max_chars": 50_000,
    "restricted_terms": list(idx.DEFAULT_RESTRICTED),
    "pii_audit": False,
    "redact_mode": "",
    "redact_ocr": False,
    "confidential_terms": "",
    "pii_categories": list(idx.redact.DEFAULT_CATEGORIES),
    "investor_out": "",
    "watermark": "",
    "watermark_bidder": "",
    "watermark_opacity": 0.18,
    "bates_prefix": "",
    "bates_start": 1,
    "normalize_vdr": False,
    "vdr_out": "",
    "audit_txt": "",
    "audit_csv": "",
    "message": "Ready.",
}
STATE_LOCK = threading.Lock()
SCAN_THREAD: threading.Thread | None = None
SERVER: ThreadingHTTPServer | None = None


def _json_bytes(data: dict) -> bytes:
    return json.dumps(data, ensure_ascii=False).encode("utf-8")


def _load_recent() -> list[dict]:
    try:
        if RECENT_FILE.is_file():
            data = json.loads(RECENT_FILE.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return data[:20]
    except Exception:
        pass
    return []


def _save_recent(entry: dict) -> None:
    items = [e for e in _load_recent() if e.get("input_dir") != entry.get("input_dir")]
    items.insert(0, entry)
    try:
        RECENT_FILE.write_text(json.dumps(items[:20], indent=2), encoding="utf-8")
    except Exception:
        pass


def _browse_directory() -> tuple[bool, str, str]:
    try:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk()
        root.withdraw()
        try:
            root.attributes("-topmost", True)
        except Exception:
            pass
        path = filedialog.askdirectory(title="Select folder")
        root.destroy()
        if path:
            return True, path, ""
        return False, "", "Cancelled"
    except Exception as exc:
        return False, "", f"Browse unavailable ({exc}). Paste a path instead."


def _set_state(**kwargs) -> None:
    with STATE_LOCK:
        STATE.update(kwargs)


def _capability_status() -> dict:
    return idx.redact.capability_status()


def _get_state() -> dict:
    with STATE_LOCK:
        data = dict(STATE)
    data["version"] = idx.APP_VERSION
    data["capabilities"] = _capability_status()
    return data


def _run_scan(payload: dict) -> None:
    input_dir = Path(payload.get("input_dir") or "").expanduser()
    out_raw = (payload.get("out_dir") or "").strip()
    out_dir = Path(out_raw).expanduser() if out_raw else Path(str(input_dir) + "_out")
    deep = bool(payload.get("deep"))
    try:
        max_chars = int(payload.get("max_chars") or 50_000)
    except (TypeError, ValueError):
        max_chars = 50_000
    terms_raw = payload.get("restricted_terms")
    if terms_raw is None or str(terms_raw).strip() == "":
        terms = list(idx.DEFAULT_RESTRICTED)
    else:
        terms = [t.strip() for t in str(terms_raw).split(",") if t.strip()]
    dd_preset = str(payload.get("dd_preset") or idx.tax.DEFAULT_PRESET).strip().lower()
    dd_config = payload.get("dd_taxonomy") if dd_preset == "custom" else None
    pii_audit = bool(payload.get("pii_audit"))
    redact_copy = bool(payload.get("redact_copy"))
    redact_ocr = bool(payload.get("redact_ocr"))
    confidential_terms = str(payload.get("confidential_terms") or "")
    raw_categories = payload.get("pii_categories")
    if isinstance(raw_categories, list):
        pii_categories = [str(item).strip() for item in raw_categories if str(item).strip()]
    elif raw_categories:
        pii_categories = [t.strip() for t in str(raw_categories).split(",") if t.strip()]
    else:
        pii_categories = list(idx.redact.DEFAULT_CATEGORIES)
    redact_mode = "redact" if redact_copy else ("flag" if pii_audit else None)
    investor_out = (payload.get("investor_out") or "").strip() or None
    if redact_mode == "flag" and investor_out is None:
        investor_out = str(out_dir / "investor_clean")
    if redact_mode:
        pii_audit = True
    watermark_on = bool(payload.get("watermark_on"))
    watermark_text = str(payload.get("watermark") or "").strip()
    watermark_bidder = str(payload.get("watermark_bidder") or "").strip()
    if not watermark_on:
        watermark_text = ""
        watermark_bidder = ""
    try:
        watermark_opacity = float(payload.get("watermark_opacity") or 0.18)
    except (TypeError, ValueError):
        watermark_opacity = 0.18
    bates_on = bool(payload.get("bates_on"))
    bates_prefix = str(payload.get("bates_prefix") or "VDR-").strip() if bates_on else ""
    try:
        bates_start = int(payload.get("bates_start") or 1)
    except (TypeError, ValueError):
        bates_start = 1
    normalize_vdr = bool(payload.get("normalize_vdr"))
    vdr_out = (payload.get("vdr_out") or "").strip() or None

    _set_state(status="running", done=0, total=0, current="", error=None,
               out_dir=str(out_dir), input_dir=str(input_dir), deep=deep,
               max_chars=max_chars, restricted_terms=terms,
               dd_preset=dd_preset, dd_config=dd_config,
               pii_audit=pii_audit, redact_mode=redact_mode or "",
               redact_ocr=redact_ocr, confidential_terms=confidential_terms,
               pii_categories=pii_categories, investor_out=investor_out or "",
               watermark=watermark_text, watermark_bidder=watermark_bidder,
               watermark_opacity=watermark_opacity, bates_prefix=bates_prefix,
               bates_start=bates_start, normalize_vdr=normalize_vdr, vdr_out=vdr_out or "",
               audit_txt="", audit_csv="",
               message="Starting scan...")

    def on_progress(done: int, total: int, rel: str) -> None:
        _set_state(done=done, total=total, current=rel,
                   message=f"Indexed {done}/{total}: {rel}")

    try:
        if not input_dir.is_dir():
            raise FileNotFoundError(f"Data-room folder not found: {input_dir}")
        idx.tax.resolve_taxonomy(None if dd_preset == "custom" else dd_preset, dd_config)
        code = idx.run_indexer(input_dir, out_dir, terms, deep=deep,
                               max_chars=max_chars, on_progress=on_progress,
                               dd_preset=None if dd_preset == "custom" else dd_preset,
                               dd_config=dd_config, pii_audit=pii_audit,
                               redact_mode=redact_mode, redact_ocr=redact_ocr,
                               confidential_terms=confidential_terms,
                               pii_categories=pii_categories,
                               investor_out=investor_out,
                               watermark=watermark_text or None,
                               watermark_bidder=watermark_bidder or None,
                               watermark_opacity=watermark_opacity,
                               bates_prefix=bates_prefix or None,
                               bates_start=bates_start,
                               normalize_vdr=normalize_vdr,
                               vdr_out=vdr_out)
        if code != 0:
            raise RuntimeError("Indexer returned a non-zero exit code.")
        pii = (idx.LAST_RESULT or {}).get("pii") or {}
        stamp_info = (idx.LAST_RESULT or {}).get("stamp") or {}
        vdr_info = (idx.LAST_RESULT or {}).get("vdr") or {}
        audit_txt = str(out_dir / "redaction_audit.txt") if pii else ""
        audit_csv = str(out_dir / "redaction_audit.csv") if pii else ""
        investor_path = pii.get("investor_out") or (idx.LAST_RESULT or {}).get("investor_out") or ""
        _save_recent({
            "input_dir": str(input_dir.resolve()),
            "out_dir": str(out_dir.resolve()),
            "deep": deep,
            "ts": datetime.now().strftime("%Y-%m-%d %H:%M"),
        })
        done_msg = f"Done: {out_dir / 'index.html'}"
        if pii:
            done_msg += (
                f" | PII hits: {pii.get('hit_count') or 0}"
                f" | Audit: {audit_txt}"
            )
            if investor_path:
                done_msg += f" | Investor copy: {investor_path}"
            for note in pii.get("notes") or []:
                done_msg += f" | {note}"
        if stamp_info:
            done_msg += f" | Stamped: {stamp_info.get('stamped_count') or 0}"
            if stamp_info.get("bates_range"):
                done_msg += f" | Bates: {stamp_info.get('bates_range')}"
            for note in stamp_info.get("notes") or []:
                done_msg += f" | {note}"
        if vdr_info:
            done_msg += f" | VDR files: {vdr_info.get('normalized_count') or 0}"
        _set_state(status="done", message=done_msg,
                   out_dir=str(out_dir.resolve()),
                   audit_txt=audit_txt, audit_csv=audit_csv,
                   investor_out=investor_path)
    except Exception as exc:
        _set_state(status="error", error=str(exc),
                   message=f"Error: {exc}")
        traceback.print_exc()


APP_HTML = r"""<!DOCTYPE html>
<html lang="en"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="icon" href="data:,">
<title>Data-Room Indexer</title>
<style>
:root{--bg:#f4f6f9;--panel:#fff;--ink:#0f172a;--muted:#64748b;--line:#e2e8f0;--navy:#0b1f33;--accent:#1d4ed8;--ok:#166534;--bad:#991b1b}
*{box-sizing:border-box}
html,body{max-width:100%;overflow-x:hidden}
body{margin:0;font:14px/1.45 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;background:var(--bg);color:var(--ink)}
.top{background:linear-gradient(135deg,#0b1f33,#16324f);color:#fff;padding:18px 22px}
.top h1{margin:0;font-size:1.3rem}
.top p{margin:6px 0 0;opacity:.85}
.wrap{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,280px);gap:16px;padding:18px;max-width:1100px;margin:0 auto}
.card{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:16px;box-shadow:0 8px 24px rgba(15,23,42,.06);min-width:0}
label{display:block;font-size:12px;text-transform:uppercase;letter-spacing:.06em;color:var(--muted);margin:12px 0 6px}
.row{display:flex;gap:8px;min-width:0}
input[type=text],input[type=number]{flex:1;width:100%;min-width:0;padding:10px 12px;border:1px solid var(--line);border-radius:8px}
button{border:1px solid var(--line);background:#fff;border-radius:8px;padding:10px 12px;cursor:pointer}
button.primary{background:var(--navy);color:#fff;border-color:var(--navy)}
button:disabled{opacity:.55;cursor:not-allowed}
.switch{display:flex;align-items:center;gap:10px;margin-top:12px}
.status{margin-top:14px;padding:10px 12px;background:#eef2f7;border-radius:8px;min-height:44px;max-width:100%;overflow-wrap:anywhere;word-break:break-word}
.bar{height:8px;background:#e2e8f0;border-radius:999px;overflow:hidden;margin-top:10px}
.bar>i{display:block;height:100%;width:0;background:var(--accent)}
.actions{display:flex;flex-wrap:wrap;gap:8px;margin-top:12px}
.recent button{display:block;width:100%;max-width:100%;text-align:left;margin-bottom:8px;white-space:normal;overflow-wrap:anywhere}
.viewer-shell{padding:0 12px 24px}
.iframe{width:100%;height:82vh;min-height:640px;border:1px solid var(--line);border-radius:12px;background:#fff}
.err{color:var(--bad)}.ok{color:var(--ok)}
.dropzone{margin-top:12px;border:2px dashed #94a3b8;border-radius:12px;padding:16px;text-align:center;background:#f8fafc}
.dropzone.over{border-color:#1d4ed8;background:#eff6ff}
.dropzone p{margin:8px 0;color:var(--muted)}
.dropzone .pick{display:flex;gap:8px;justify-content:center;flex-wrap:wrap}
select,textarea{width:100%;padding:10px 12px;border:1px solid var(--line);border-radius:8px;background:#fff;color:var(--ink);font:inherit}
.tax-editor{margin-top:10px;border:1px solid var(--line);border-radius:10px;padding:10px;background:#f8fafc}
.tax-row{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.4fr) auto;gap:8px;margin-bottom:8px}
.tax-row input,.tax-row textarea{min-width:0}
.tax-actions{display:flex;gap:8px;flex-wrap:wrap;margin-top:8px}
.pii-cats{display:flex;flex-wrap:wrap;gap:10px 14px;margin:4px 0 8px}
.pii-cats label{margin:0;text-transform:none;letter-spacing:0;font-size:13px;color:var(--ink);display:flex;align-items:center;gap:6px}
.cap-badges{display:flex;flex-wrap:wrap;gap:8px;margin-top:10px}
.cap-badge{display:inline-flex;align-items:center;gap:6px;padding:4px 10px;border-radius:999px;font-size:12px;background:rgba(255,255,255,.12);color:#e2e8f0}
.cap-badge.bundled{background:#14532d;color:#dcfce7}
.cap-badge.system{background:#1e3a8a;color:#dbeafe}
.cap-badge.missing{background:#7f1d1d;color:#fee2e2}
.section-title{margin:18px 0 6px;font-size:13px;letter-spacing:.04em;text-transform:uppercase;color:var(--muted)}
.grid-2{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:8px}
@media(max-width:700px){.grid-2{grid-template-columns:minmax(0,1fr)}}
@media(max-width:900px){.tax-row{grid-template-columns:1fr}}
@media(max-width:900px){.wrap{grid-template-columns:minmax(0,1fr)}.iframe{min-height:70vh;height:75vh}}
</style></head><body>
<header class="top">
  <h1>Data-Room Indexer</h1>
  <p>Local-only executive scanner. Version __APP_VERSION__. 127.0.0.1. Offline. No telemetry. No update checks.</p>
  <div class="cap-badges" id="capBadges" aria-live="polite"></div>
</header>
<div class="wrap">
  <section class="card">
    <label>Data-Room Folder</label>
    <div class="row">
      <input id="inputDir" type="text" placeholder="/path/to/data_room">
      <button type="button" id="browseIn">Browse</button>
    </div>
    <div id="dropzone" class="dropzone">
      <strong>Drop files or a folder here</strong>
      <p>Stays on this computer. Folder structure is kept for the index and DD tags.</p>
      <div class="pick">
        <button type="button" id="pickFiles">Choose Files</button>
        <button type="button" id="pickFolder">Choose Folder</button>
      </div>
      <input id="filePick" type="file" multiple hidden>
      <input id="folderPick" type="file" webkitdirectory directory multiple hidden>
    </div>
    <label>Output Folder (optional - defaults to &lt;input&gt;_out)</label>
    <div class="row">
      <input id="outDir" type="text" placeholder="">
      <button type="button" id="browseOut">Browse</button>
    </div>
    <div class="switch">
      <input id="deep" type="checkbox">
      <label for="deep" style="margin:0;text-transform:none;letter-spacing:0;font-size:14px;color:var(--ink)">Deep Full-Text Index (--deep)</label>
    </div>
    <label>Max Chars per File</label>
    <input id="maxChars" type="number" value="50000" min="1000" step="1000">
    <label>Restricted Terms</label>
    <input id="terms" type="text">
    <label>DD Taxonomy Preset</label>
    <select id="ddPreset">
      <option value="mining">Mining &amp; Resources</option>
      <option value="custom">Custom taxonomy</option>
    </select>
    <div class="tax-actions">
      <button type="button" id="customizeBtn">Customize this preset</button>
    </div>
    <div id="taxEditor" class="tax-editor" hidden>
      <div id="taxRows"></div>
      <div class="tax-actions">
        <button type="button" id="addSectionBtn">Add section</button>
        <button type="button" id="jsonToggleBtn">Edit as JSON</button>
      </div>
      <textarea id="taxJson" rows="8" hidden spellcheck="false"></textarea>
    </div>
    <div class="switch">
      <input id="piiAudit" type="checkbox">
      <label for="piiAudit" style="margin:0;text-transform:none;letter-spacing:0;font-size:14px;color:var(--ink)">Confidential Info / PII Audit</label>
    </div>
    <div class="switch">
      <input id="redactCopy" type="checkbox">
      <label for="redactCopy" style="margin:0;text-transform:none;letter-spacing:0;font-size:14px;color:var(--ink)">Generate Auto-Redacted Investor Copy</label>
    </div>
    <div class="switch">
      <input id="redactOcr" type="checkbox">
      <label for="redactOcr" style="margin:0;text-transform:none;letter-spacing:0;font-size:14px;color:var(--ink)">OCR Redaction for Scanned PDFs</label>
    </div>
    <label>PII Categories</label>
    <div class="pii-cats">
      <label><input type="checkbox" class="piiCat" value="email" checked> Email</label>
      <label><input type="checkbox" class="piiCat" value="phone" checked> Phone</label>
      <label><input type="checkbox" class="piiCat" value="abn" checked> ABN</label>
      <label><input type="checkbox" class="piiCat" value="tfn" checked> TFN</label>
      <label><input type="checkbox" class="piiCat" value="bank" checked> Bank BSB / account</label>
      <label><input type="checkbox" class="piiCat" value="custom" checked> Custom terms</label>
    </div>
    <label>Custom Confidential Names / Terms</label>
    <textarea id="confidentialTerms" rows="3" placeholder="Comma or newline separated. Multi-word names are supported."></textarea>
    <h2 class="section-title">Investor Watermark and Bates Stamping</h2>
    <div class="switch">
      <input id="watermarkOn" type="checkbox">
      <label for="watermarkOn" style="margin:0;text-transform:none;letter-spacing:0;font-size:14px;color:var(--ink)">Enable investor watermarking</label>
    </div>
    <label>Bidder / Recipient Name</label>
    <input id="watermarkBidder" type="text" placeholder="Bidder A">
    <label>Custom Watermark Text (optional override)</label>
    <input id="watermarkText" type="text" placeholder="CONFIDENTIAL - Bidder A - 2026-12-19 - DO NOT DISTRIBUTE">
    <div class="grid-2">
      <div>
        <label>Watermark Opacity</label>
        <input id="watermarkOpacity" type="number" value="0.18" min="0.05" max="0.60" step="0.01">
      </div>
      <div>
        <label>Bates Starting Number</label>
        <input id="batesStart" type="number" value="1" min="1" step="1">
      </div>
    </div>
    <div class="switch">
      <input id="batesOn" type="checkbox">
      <label for="batesOn" style="margin:0;text-transform:none;letter-spacing:0;font-size:14px;color:var(--ink)">Enable Bates numbering</label>
    </div>
    <label>Bates Prefix</label>
    <input id="batesPrefix" type="text" value="VDR-">
    <h2 class="section-title">Clean VDR Renumbering Export</h2>
    <div class="switch">
      <input id="normalizeVdr" type="checkbox">
      <label for="normalizeVdr" style="margin:0;text-transform:none;letter-spacing:0;font-size:14px;color:var(--ink)">Export numbered institutional VDR tree</label>
    </div>
    <label>VDR Output Folder (optional)</label>
    <input id="vdrOut" type="text" placeholder="Defaults to &lt;out&gt;/investor_vdr">
    <div class="actions">
      <button class="primary" type="button" id="runBtn">Run Scan</button>
      <button type="button" id="viewBtn" disabled>View Report</button>
      <button type="button" id="docxBtn" disabled>Export DOCX</button>
      <button type="button" id="pptxBtn" disabled>Export PPTX</button>
      <button type="button" id="auditBtn" disabled>Download Audit Log</button>
      <button type="button" id="openBtn" disabled>Open Standalone Report</button>
      <button type="button" id="folderBtn" disabled>Open Output Folder</button>
    </div>
    <div class="status" id="status">Ready.</div>
    <div class="bar"><i id="prog"></i></div>
  </section>
  <aside class="card">
    <h2 style="margin:0 0 10px;font-size:14px">Recent Runs</h2>
    <div class="recent" id="recent"></div>
  </aside>
</div>
<div id="viewerWrap" class="viewer-shell" hidden>
  <iframe class="iframe" id="viewer" title="Report"></iframe>
</div>
<script>
const termsEl=document.getElementById('terms');
termsEl.value='confidential,privileged,draft,internal,NDA';
let presetCatalog={presets:[]};
let customSections=[];
let jsonMode=false;
function escHtml(s){return String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}
function presetById(id){return (presetCatalog.presets||[]).find(p=>p.id===id);}
function renderPresetSelect(){
  const sel=document.getElementById('ddPreset');
  const current=sel.value||presetCatalog.default||'mining';
  const items=presetCatalog.presets||[];
  sel.innerHTML=items.map(p=>'<option value="'+escHtml(p.id)+'">'+escHtml(p.name)+'</option>').join('')
    +'<option value="custom">Custom taxonomy</option>';
  const ids=items.map(p=>p.id).concat(['custom']);
  sel.value=ids.indexOf(current)>=0?current:(presetCatalog.default||'mining');
}
function saveCustom(){
  try{localStorage.setItem('dataroom_dd_custom', JSON.stringify({name:'Custom taxonomy', mode:'primary', sections:customSections}));}catch(e){}
}
function renderTaxRows(){
  const el=document.getElementById('taxRows');
  el.innerHTML=customSections.map((s,i)=>'<div class="tax-row" data-i="'+i+'">'+
    '<input type="text" data-k="name" value="'+escHtml(s.name||'')+'" placeholder="Section name">'+
    '<textarea data-k="keywords" rows="2" placeholder="Keywords, comma separated">'+escHtml((s.keywords||[]).join(', '))+'</textarea>'+
    '<button type="button" data-k="remove">Remove</button></div>').join('');
  el.querySelectorAll('.tax-row').forEach(row=>{
    const i=+row.dataset.i;
    row.querySelector('[data-k=name]').oninput=e=>{customSections[i].name=e.target.value; saveCustom();};
    row.querySelector('[data-k=keywords]').oninput=e=>{
      customSections[i].keywords=e.target.value.split(',').map(x=>x.trim()).filter(Boolean);
      saveCustom();
    };
    row.querySelector('[data-k=remove]').onclick=()=>{customSections.splice(i,1); renderTaxRows(); saveCustom();};
  });
}
function showTaxEditor(show){
  document.getElementById('taxEditor').hidden=!show;
}
function loadCustomIntoEditor(sections){
  customSections=(sections||[]).map(s=>({name:s.name||'', keywords:[...(s.keywords||[])]}));
  jsonMode=false;
  document.getElementById('taxJson').hidden=true;
  document.getElementById('taxRows').hidden=false;
  renderTaxRows();
  showTaxEditor(true);
  saveCustom();
}
function currentTaxonomy(){
  if(jsonMode){
    return JSON.parse(document.getElementById('taxJson').value);
  }
  return {name:'Custom taxonomy', mode:'primary', sections:customSections};
}
async function loadPresets(){
  presetCatalog=await api('/api/dd-presets');
  renderPresetSelect();
  try{
    const saved=JSON.parse(localStorage.getItem('dataroom_dd_custom')||'null');
    if(saved && saved.sections) customSections=saved.sections;
  }catch(e){}
}
document.getElementById('ddPreset').onchange=()=>{
  const custom=document.getElementById('ddPreset').value==='custom';
  if(custom && !customSections.length){
    const mining=presetById('mining');
    loadCustomIntoEditor(mining?mining.sections:[]);
  }else{
    showTaxEditor(custom);
    if(custom) renderTaxRows();
  }
};
document.getElementById('customizeBtn').onclick=()=>{
  const id=document.getElementById('ddPreset').value;
  const source=presetById(id==='custom'?'mining':id)||presetById('mining');
  document.getElementById('ddPreset').value='custom';
  loadCustomIntoEditor(source?source.sections:[]);
};
document.getElementById('addSectionBtn').onclick=()=>{
  customSections.push({name:'', keywords:[]});
  renderTaxRows();
  saveCustom();
};
document.getElementById('jsonToggleBtn').onclick=()=>{
  const box=document.getElementById('taxJson');
  if(!jsonMode){
    box.value=JSON.stringify({name:'Custom taxonomy', mode:'primary', sections:customSections}, null, 2);
    box.hidden=false;
    document.getElementById('taxRows').hidden=true;
    jsonMode=true;
  }else{
    try{
      const parsed=JSON.parse(box.value);
      const sections=parsed.sections||parsed;
      if(!Array.isArray(sections)) throw new Error('JSON needs a sections list');
      loadCustomIntoEditor(sections);
    }catch(e){ setStatus('Custom taxonomy JSON is not valid.','err'); }
  }
};
async function api(path, opts){
  const r=await fetch(path, opts); const j=await r.json(); if(!r.ok) throw new Error(j.error||r.statusText); return j;
}
function setStatus(text, cls){const s=document.getElementById('status'); s.textContent=text; s.className='status '+(cls||'');}
function capLabel(item){
  const source=(item&&item.source)||'missing';
  if(source==='bundled') return 'Bundled';
  if(source==='system') return 'System';
  return 'Missing';
}
function renderCapabilities(caps){
  const el=document.getElementById('capBadges');
  if(!el) return;
  const pymu=(caps&&caps.pymupdf)||{};
  const tess=(caps&&caps.tesseract)||{};
  const pymuSrc=(pymu.source||'missing');
  const tessSrc=(tess.source||'missing');
  el.innerHTML=
    '<span class="cap-badge '+pymuSrc+'">PyMuPDF (PDF Redact/Watermark/Bates): '+capLabel(pymu)+'</span>'+
    '<span class="cap-badge '+tessSrc+'">Tesseract OCR (Scanned PDFs): '+capLabel(tess)+'</span>';
}
async function refreshRecent(){
  const data=await api('/api/recent'); const el=document.getElementById('recent');
  if(!data.items.length){el.innerHTML='<div style="color:#64748b">No recent runs yet.</div>'; return;}
  el.innerHTML=data.items.map(it=>'<button type="button" data-in="'+it.input_dir+'" data-out="'+(it.out_dir||'')+'" data-deep="'+(it.deep?1:0)+'">'+
    '<strong>'+it.input_dir+'</strong><br><span style="color:#64748b;font-size:12px">'+(it.ts||'')+(it.deep?' - deep':'')+'</span></button>').join('');
  el.querySelectorAll('button').forEach(b=>b.onclick=()=>{
    document.getElementById('inputDir').value=b.dataset.in;
    document.getElementById('outDir').value=b.dataset.out||'';
    document.getElementById('deep').checked=b.dataset.deep==='1';
  });
}
async function browse(target){
  try{
    const j=await api('/api/browse',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
    if(j.path) document.getElementById(target).value=j.path;
    else if(j.error) setStatus(j.error,'err');
  }catch(e){setStatus(String(e),'err');}
}
document.getElementById('browseIn').onclick=()=>browse('inputDir');
document.getElementById('browseOut').onclick=()=>browse('outDir');

function fileRel(file){
  const rel=(file.webkitRelativePath||file.name||'').replace(/\\/g,'/').replace(/^\/+/,'');
  return rel||file.name;
}
function entryFile(entry){
  return new Promise((resolve,reject)=>entry.file(resolve,reject));
}
function readEntries(reader){
  return new Promise((resolve,reject)=>reader.readEntries(resolve,reject));
}
async function filesFromEntry(entry){
  if(!entry) return [];
  if(entry.isFile){
    const file=await entryFile(entry);
    let rel=(entry.fullPath||file.name||'').replace(/^\/+/,'');
    if(!rel) rel=fileRel(file);
    return [{file, rel}];
  }
  if(entry.isDirectory){
    const reader=entry.createReader();
    const children=[];
    let batch;
    do{
      batch=await readEntries(reader);
      children.push(...batch);
    }while(batch.length);
    const out=[];
    for(const child of children) out.push(...await filesFromEntry(child));
    return out;
  }
  return [];
}
async function pairsFromList(fileList){
  return [...fileList].map(file=>({file, rel:fileRel(file)}));
}
async function pairsFromDataTransfer(dt){
  const items=[...(dt.items||[])];
  if(items.length && items[0].webkitGetAsEntry){
    const groups=await Promise.all(items.map(item=>{
      const entry=item.webkitGetAsEntry&&item.webkitGetAsEntry();
      return entry? filesFromEntry(entry): Promise.resolve([]);
    }));
    const flat=groups.flat();
    if(flat.length) return flat;
  }
  return pairsFromList(dt.files||[]);
}
async function uploadPairs(pairs){
  if(!pairs.length){setStatus('No files in that drop.','err'); return;}
  const fd=new FormData();
  pairs.forEach(({file, rel})=>{
    fd.append('relpath', rel);
    fd.append('file', file, file.name||'file');
  });
  setStatus('Staging '+pairs.length+' file(s) locally...','');
  const r=await fetch('/api/upload',{method:'POST', body:fd});
  const j=await r.json();
  if(!r.ok) throw new Error(j.error||'Upload failed');
  document.getElementById('inputDir').value=j.input_dir||'';
  setStatus(j.message||('Staged '+(j.files||0)+' file(s). Click Run Scan.'), 'ok');
}
const drop=document.getElementById('dropzone');
['dragenter','dragover'].forEach(ev=>drop.addEventListener(ev, e=>{e.preventDefault(); drop.classList.add('over');}));
['dragleave','drop'].forEach(ev=>drop.addEventListener(ev, e=>{e.preventDefault(); drop.classList.remove('over');}));
window.addEventListener('dragover', e=>e.preventDefault());
window.addEventListener('drop', async e=>{
  e.preventDefault();
  drop.classList.remove('over');
  try{
    if(!e.dataTransfer) return;
    const pairs=await pairsFromDataTransfer(e.dataTransfer);
    if(!pairs.length) return;
    await uploadPairs(pairs);
  }catch(err){ setStatus(String(err.message||err),'err'); }
});
document.getElementById('pickFiles').onclick=()=>document.getElementById('filePick').click();
document.getElementById('pickFolder').onclick=()=>document.getElementById('folderPick').click();
async function onPicked(input){
  try{ await uploadPairs(await pairsFromList(input.files||[])); }
  catch(err){ setStatus(String(err.message||err),'err'); }
  input.value='';
}
document.getElementById('filePick').onchange=e=>onPicked(e.target);
document.getElementById('folderPick').onchange=e=>onPicked(e.target);

let polling=null;
async function poll(){
  const s=await api('/api/status');
  renderCapabilities(s.capabilities||{});
  const pct=s.total? Math.round(100*s.done/s.total): (s.status==='done'?100:0);
  document.getElementById('prog').style.width=pct+'%';
  setStatus(s.message||s.status, s.status==='error'?'err':(s.status==='done'?'ok':''));
  const ready=s.status==='done' && s.out_dir;
  document.getElementById('viewBtn').disabled=!ready;
  document.getElementById('openBtn').disabled=!ready;
  document.getElementById('folderBtn').disabled=!ready;
  document.getElementById('docxBtn').disabled=!ready;
  document.getElementById('pptxBtn').disabled=!ready;
  document.getElementById('auditBtn').disabled=!(ready && s.audit_txt);
  document.getElementById('runBtn').disabled = s.status==='running';
  if(s.status==='done'||s.status==='error'||s.status==='idle'){ if(polling){clearInterval(polling); polling=null;} }
  if(s.status==='done') refreshRecent();
  return s;
}
document.getElementById('runBtn').onclick=async()=>{
  const body={
    input_dir:document.getElementById('inputDir').value.trim(),
    out_dir:document.getElementById('outDir').value.trim(),
    deep:document.getElementById('deep').checked,
    max_chars:Number(document.getElementById('maxChars').value||50000),
    restricted_terms:document.getElementById('terms').value,
    dd_preset:document.getElementById('ddPreset').value,
    dd_taxonomy:document.getElementById('ddPreset').value==='custom'?currentTaxonomy():null,
    pii_audit:document.getElementById('piiAudit').checked || document.getElementById('redactCopy').checked,
    redact_copy:document.getElementById('redactCopy').checked,
    redact_ocr:document.getElementById('redactOcr').checked,
    confidential_terms:document.getElementById('confidentialTerms').value,
    pii_categories:[...document.querySelectorAll('.piiCat:checked')].map(el=>el.value),
    watermark_on:document.getElementById('watermarkOn').checked,
    watermark:document.getElementById('watermarkText').value.trim(),
    watermark_bidder:document.getElementById('watermarkBidder').value.trim(),
    watermark_opacity:Number(document.getElementById('watermarkOpacity').value||0.18),
    bates_on:document.getElementById('batesOn').checked,
    bates_prefix:document.getElementById('batesPrefix').value.trim()||'VDR-',
    bates_start:Number(document.getElementById('batesStart').value||1),
    normalize_vdr:document.getElementById('normalizeVdr').checked,
    vdr_out:document.getElementById('vdrOut').value.trim()
  };
  if(!body.input_dir){setStatus('Choose a Data-Room Folder.','err'); return;}
  if(body.dd_preset==='custom'){
    try{ body.dd_taxonomy=currentTaxonomy(); }
    catch(e){ setStatus('Custom taxonomy JSON is not valid.','err'); return; }
  }
  document.getElementById('viewerWrap').hidden=true;
  await api('/api/scan',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  if(polling) clearInterval(polling);
  polling=setInterval(poll, 400);
  poll();
};
document.getElementById('viewBtn').onclick=async()=>{
  const s=await poll();
  if(!s.out_dir) return;
  document.getElementById('viewer').src='/view/index.html?ts='+Date.now();
  document.getElementById('viewerWrap').hidden=false;
};
async function exportOffice(fmt){
  try{
    const j=await api('/api/export',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({format:fmt})});
    (j.files||[]).forEach(name=>{
      const a=document.createElement('a');
      a.href='/view/'+encodeURIComponent(name)+'?ts='+Date.now();
      a.download=name;
      document.body.appendChild(a); a.click(); a.remove();
    });
    if(j.errors && j.errors.length) setStatus(j.errors.join(' '), 'err');
    else setStatus('Exported '+(j.files||[]).join(', '), 'ok');
  }catch(e){ setStatus(String(e.message||e),'err'); }
}
document.getElementById('docxBtn').onclick=()=>exportOffice('docx');
document.getElementById('pptxBtn').onclick=()=>exportOffice('pptx');
document.getElementById('auditBtn').onclick=async()=>{
  const s=await poll();
  if(!s.audit_txt) return;
  ['redaction_audit.txt','redaction_audit.csv'].forEach(name=>{
    const a=document.createElement('a');
    a.href='/view/'+encodeURIComponent(name)+'?ts='+Date.now();
    a.download=name;
    document.body.appendChild(a); a.click(); a.remove();
  });
};
document.getElementById('openBtn').onclick=()=>api('/api/open-report',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
document.getElementById('folderBtn').onclick=()=>api('/api/open-folder',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});
loadPresets().catch(e=>setStatus(String(e.message||e),'err'));
refreshRecent(); poll();
</script>
</body></html>
"""


def _upload_root() -> Path:
    root = APP_DIR / ".upload_sessions"
    root.mkdir(parents=True, exist_ok=True)
    return root


def clear_upload_sessions() -> None:
    """Delete staged upload sessions. Called on startup and before each new drop."""
    root = _upload_root()
    for child in list(root.iterdir()):
        if child.is_dir():
            shutil.rmtree(child, ignore_errors=True)
        else:
            try:
                child.unlink()
            except OSError:
                pass


def _new_session_dir() -> Path:
    global SESSION_DIR
    clear_upload_sessions()
    session = _upload_root() / datetime.now().strftime("%Y%m%d%H%M%S%f")
    session.mkdir()
    SESSION_DIR = session
    return session


def safe_relative(rel: str) -> tuple[Path | None, str]:
    """Return a safe relative path, or (None, reason) for traversal and unsupported files."""
    text = (rel or "").replace("\\", "/").replace("\x00", "")
    text = re.sub(r"^[A-Za-z]:", "", text).lstrip("/")
    parts: list[str] = []
    for part in text.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            return None, "traversal"
        if part.startswith("."):
            return None, "hidden"
        if ":" in part:
            return None, "unsafe"
        parts.append(part)
    if not parts:
        return None, "empty"
    if Path(parts[-1]).suffix.lower() not in idx.SUPPORTED:
        return None, "unsupported"
    return Path(*parts), ""


def stage_uploads(pairs: list[tuple[str, bytes]]) -> dict:
    """Copy uploaded files into a fresh local session directory. Offline only."""
    with UPLOAD_LOCK:
        if _get_state().get("status") == "running":
            return {"ok": False, "status": 409, "error": "Scan already running"}
        session = _new_session_dir()
        written = 0
        skipped = 0
        root = session.resolve()
        for rel, data in pairs:
            dest_rel, _reason = safe_relative(rel)
            if dest_rel is None:
                skipped += 1
                continue
            dest = (session / dest_rel).resolve()
            try:
                dest.relative_to(root)
            except ValueError:
                skipped += 1
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
            written += 1
        if written == 0:
            return {
                "ok": False,
                "status": 400,
                "files": 0,
                "skipped": skipped,
                "input_dir": str(session),
                "error": "No supported files to stage. Drop PDF, Word, PowerPoint, Excel, or CSV files.",
            }
        message = f"Staged {written} file(s) locally."
        if skipped:
            message += f" Skipped {skipped} unsupported or unsafe path(s)."
        message += " Click Run Scan."
        return {
            "ok": True,
            "status": 200,
            "input_dir": str(session),
            "files": written,
            "skipped": skipped,
            "message": message,
        }


def _parse_upload(content_type: str, body: bytes) -> list[tuple[str, bytes]]:
    header = f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("utf-8", "replace")
    message = message_from_bytes(header + body, policy=email_default)
    if not message.is_multipart():
        return []
    relpaths: list[str] = []
    files: list[tuple[str, bytes]] = []
    for part in message.iter_parts():
        name = part.get_param("name", header="content-disposition") or ""
        filename = part.get_filename() or ""
        payload = part.get_payload(decode=True)
        if payload is None:
            payload = b""
        if name == "relpath":
            relpaths.append(bytes(payload).decode("utf-8", "replace").strip())
        elif name == "file" or filename:
            files.append((filename, bytes(payload)))
    pairs: list[tuple[str, bytes]] = []
    for index, (filename, payload) in enumerate(files):
        rel = relpaths[index] if index < len(relpaths) and relpaths[index] else filename
        pairs.append((rel, payload))
    return pairs


def _export_kwargs(result: dict) -> dict:
    return {
        "source": result.get("source") or "",
        "generated": result.get("generated") or "",
        "deep": bool(result.get("deep")),
        "rows": result.get("rows") or [],
        "hits": result.get("hits") or {},
        "missing": result.get("missing") or [],
    }


def _ensure_result(st: dict) -> dict:
    out = Path(st.get("out_dir") or "")
    if not out.is_dir() or not (out / "index.html").is_file():
        raise FileNotFoundError("Run a scan before exporting.")
    resolved = str(out.resolve())
    result = idx.LAST_RESULT
    if result.get("out_dir") == resolved and "rows" in result:
        return result
    src = Path(st.get("input_dir") or "")
    if not src.is_dir():
        raise FileNotFoundError("Run a scan before exporting.")
    terms = st.get("restricted_terms") or list(idx.DEFAULT_RESTRICTED)
    preset = st.get("dd_preset") or idx.tax.DEFAULT_PRESET
    code = idx.run_indexer(
        src, out, terms, deep=bool(st.get("deep")),
        max_chars=int(st.get("max_chars") or 50_000),
        dd_preset=None if preset == "custom" else preset,
        dd_config=st.get("dd_config") if preset == "custom" else None,
        pii_audit=bool(st.get("pii_audit")),
        redact_mode=st.get("redact_mode") or None,
        redact_ocr=bool(st.get("redact_ocr")),
        confidential_terms=st.get("confidential_terms") or "",
        pii_categories=st.get("pii_categories") or None,
        investor_out=st.get("investor_out") or None,
        watermark=st.get("watermark") or None,
        watermark_bidder=st.get("watermark_bidder") or None,
        watermark_opacity=st.get("watermark_opacity") or 0.18,
        bates_prefix=st.get("bates_prefix") or None,
        bates_start=st.get("bates_start") or 1,
        normalize_vdr=bool(st.get("normalize_vdr")),
        vdr_out=st.get("vdr_out") or None,
    )
    if code not in (0, 2) or "rows" not in idx.LAST_RESULT:
        raise RuntimeError("Could not rebuild the index for export.")
    return idx.LAST_RESULT


class Handler(BaseHTTPRequestHandler):
    server_version = "DataRoomIndexer/1.0"

    def log_message(self, fmt: str, *args) -> None:  # quieter
        stream = sys.stderr
        if stream is None:
            return
        try:
            stream.write("%s - %s\n" % (self.address_string(), fmt % args))
        except Exception:
            return

    def _send(self, code: int, body: bytes, content_type: str = "application/json; charset=utf-8") -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            data = json.loads(raw.decode("utf-8") or "{}")
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        if path == "/favicon.ico":
            self.send_response(204)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return
        if path == "/":
            page = APP_HTML.replace("__APP_VERSION__", idx.APP_VERSION).encode("utf-8")
            self._send(200, page, "text/html; charset=utf-8")
            return
        if path == "/api/status":
            self._send(200, _json_bytes(_get_state()))
            return
        if path == "/api/dd-presets":
            presets = []
            for item in idx.tax.list_presets():
                presets.append({
                    "id": item["id"],
                    "name": item["name"],
                    "mode": item["mode"],
                    "sections": item["sections"],
                })
            self._send(200, _json_bytes({"default": idx.tax.DEFAULT_PRESET, "presets": presets}))
            return
        if path == "/api/recent":
            self._send(200, _json_bytes({"items": _load_recent()}))
            return
        if path == "/api/shutdown":
            self._send(200, _json_bytes({"ok": True}))
            threading.Thread(target=_shutdown_soon, daemon=True).start()
            return
        if path.startswith("/view/"):
            st = _get_state()
            out = Path(st.get("out_dir") or "")
            rel = path[len("/view/"):] or "index.html"
            # block path traversal
            target = (out / rel).resolve()
            try:
                target.relative_to(out.resolve())
            except Exception:
                self._send(403, _json_bytes({"error": "Forbidden"}))
                return
            if not target.is_file():
                self._send(404, _json_bytes({"error": "Not found"}))
                return
            data = target.read_bytes()
            ctypes = {
                ".html": "text/html; charset=utf-8",
                ".js": "application/javascript; charset=utf-8",
                ".txt": "text/plain; charset=utf-8",
                ".csv": "text/csv; charset=utf-8",
                ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
            }
            self._send(200, data, ctypes.get(target.suffix.lower(), "application/octet-stream"))
            return
        self._send(404, _json_bytes({"error": "Not found"}))

    def do_POST(self) -> None:  # noqa: N802
        global SCAN_THREAD
        parsed = urlparse(self.path)
        path = parsed.path
        if path == "/api/upload":
            ctype = self.headers.get("Content-Type") or ""
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = 0
            if length > MAX_UPLOAD_BYTES:
                self._send(413, _json_bytes({"error": "Upload is too large."}))
                return
            if "multipart/form-data" not in ctype.lower():
                self._send(400, _json_bytes({"error": "Expected a multipart upload."}))
                return
            body = self.rfile.read(length) if length else b""
            try:
                pairs = _parse_upload(ctype, body)
            except Exception as exc:
                self._send(400, _json_bytes({"error": f"Could not read the upload: {exc}"}))
                return
            result = stage_uploads(pairs)
            code = int(result.pop("status", 200 if result.get("ok") else 400))
            self._send(code, _json_bytes(result))
            return
        if path == "/api/export":
            payload = self._read_json()
            fmt = str(payload.get("format") or "both").lower()
            if fmt not in {"docx", "pptx", "both"}:
                self._send(400, _json_bytes({"error": "format must be docx, pptx, or both"}))
                return
            try:
                result = _ensure_result(_get_state())
            except Exception as exc:
                self._send(400, _json_bytes({"error": str(exc)}))
                return
            kwargs = _export_kwargs(result)
            out = Path(result["out_dir"])
            files: list[str] = []
            errors: list[str] = []
            if fmt in {"docx", "both"}:
                try:
                    dest = out / "dd_readiness.docx"
                    idx.write_dd_docx(dest, **kwargs)
                    files.append(dest.name)
                except idx.OfficeExportError as exc:
                    errors.append(str(exc))
            if fmt in {"pptx", "both"}:
                try:
                    dest = out / "dd_readiness.pptx"
                    idx.write_dd_pptx(dest, **kwargs)
                    files.append(dest.name)
                except idx.OfficeExportError as exc:
                    errors.append(str(exc))
            if not files:
                self._send(400, _json_bytes({"error": " ".join(errors) or "Export failed.", "errors": errors}))
                return
            self._send(200, _json_bytes({"ok": True, "files": files, "errors": errors}))
            return
        if path == "/api/browse":
            ok, pth, err = _browse_directory()
            self._send(200, _json_bytes({"ok": ok, "path": pth, "error": err}))
            return
        if path == "/api/scan":
            st = _get_state()
            if st.get("status") == "running":
                self._send(409, _json_bytes({"error": "Scan already running"}))
                return
            payload = self._read_json()
            SCAN_THREAD = threading.Thread(target=_run_scan, args=(payload,), daemon=True)
            SCAN_THREAD.start()
            self._send(200, _json_bytes({"ok": True}))
            return
        if path == "/api/open-report":
            st = _get_state()
            html = Path(st.get("out_dir") or "") / "index.html"
            if html.is_file():
                webbrowser.open(html.as_uri())
                self._send(200, _json_bytes({"ok": True}))
            else:
                self._send(404, _json_bytes({"error": "Report not found"}))
            return
        if path == "/api/open-folder":
            st = _get_state()
            out = Path(st.get("out_dir") or "")
            if out.is_dir():
                try:
                    if sys.platform.startswith("win"):
                        import os
                        os.startfile(out)  # type: ignore[attr-defined]
                    elif sys.platform == "darwin":
                        import subprocess
                        subprocess.Popen(["open", str(out)])
                    else:
                        import subprocess
                        subprocess.Popen(["xdg-open", str(out)])
                except Exception as exc:
                    self._send(500, _json_bytes({"error": str(exc)}))
                    return
                self._send(200, _json_bytes({"ok": True}))
            else:
                self._send(404, _json_bytes({"error": "Output folder not found"}))
            return
        if path == "/api/shutdown":
            self._send(200, _json_bytes({"ok": True}))
            threading.Thread(target=_shutdown_soon, daemon=True).start()
            return
        self._send(404, _json_bytes({"error": "Not found"}))


def _shutdown_soon() -> None:
    import time
    time.sleep(0.2)
    if SERVER is not None:
        SERVER.shutdown()


def pick_port(preferred: int) -> int:
    for port in [preferred] + list(range(preferred + 1, preferred + 30)):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise RuntimeError("No free local port found near %s" % preferred)


def main() -> int:
    global SERVER
    _ensure_stdio()
    try:
        ap = argparse.ArgumentParser(description="Local browser UI for dataroom_indexer")
        ap.add_argument("--port", type=int, default=DEFAULT_PORT)
        ap.add_argument("--no-browser", action="store_true", help="Do not open a browser (headless/CI).")
        args = ap.parse_args()
        clear_upload_sessions()
        port = pick_port(args.port)
        SERVER = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        url = f"http://127.0.0.1:{port}/"
        _safe_print(f"Data-Room Indexer {idx.APP_VERSION} running at {url}")
        write_startup_log(f"Listening on {url}")
        if not args.no_browser:
            threading.Timer(0.4, lambda: webbrowser.open(url)).start()
        try:
            SERVER.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            SERVER.server_close()
        return 0
    except SystemExit:
        raise
    except Exception:
        write_startup_log("Fatal startup error:\n" + traceback.format_exc())
        return 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception:
        write_startup_log("Fatal startup error:\n" + traceback.format_exc())
        raise SystemExit(1)
