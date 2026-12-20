# dataroom_indexer

Local-first Python 3.11+ toolkit that scans an investor data-room folder and writes a static executive HTML index, plain-text audit reports, and optional Word / PowerPoint due-diligence packs.

**Version 3.5.0** is stored in the app and printed on reports. There is no update check and no telemetry. Runtime is 100% offline: no network calls, no CDN assets, no phone-home.

The default due-diligence taxonomy is **Mining & Resources** (13 sections). **General M&A** uses the same 13 buckets with regulatory and operations names for sections 05 and 06. **Basic 5-Section** keeps the earlier Corporate / Financial / Legal / Technical / ESG checklist. Version 3.5.0 also ships 14 institutional sector packs: `saas`, `real_estate`, `energy`, `healthcare`, `financial_services`, `manufacturing`, `retail`, `construction`, `agriculture`, `vc_startup`, `oil_gas`, `hospitality`, `logistics`, and `media`. Each file gets one primary section (folder path first, then the strongest keyword score) plus secondary tags, so section totals are not inflated by cross-topic mentions. A custom JSON taxonomy can be loaded with `--dd-config` or edited in the local app.

## Install

Core (PDF text via `pypdf`, Office text via the standard library):

```bash
python3 -m pip install -r requirements.txt
```

Full offline extras (richer Excel / Word / PDF extraction, `.docx` and `.pptx` export, and PDF redaction):

```bash
python3 -m pip install -r requirements-full.txt
```

If `openpyxl`, `python-docx`, `pdfplumber`, or `python-pptx` is missing, the indexer keeps running and falls back to `pypdf` plus stdlib XML readers. Export prints a clear install message instead of crashing.

PDF auto-redaction needs `PyMuPDF` from `requirements-full.txt`. OCR redaction for scanned PDFs also needs `pytesseract`, `Pillow`, and a local Tesseract binary. The Windows `.exe` and installer bundle PyMuPDF and, when staged at build time, portable Tesseract plus `tessdata`, so end users do not install Python packages or edit PATH. If PyMuPDF or Tesseract is missing, the indexer keeps running, writes a clear message, and quarantines files that cannot be redacted safely.

## Quick start

```bash
python3 indexer.py ./sample_room --out ./out
```

Deep full-text index (search inside documents + content DD tagging):

```bash
python3 indexer.py ./sample_room --out ./out_deep --deep
python3 indexer.py ./sample_room --out ./out_deep --deep --max-chars 50000
```

Word and PowerPoint readiness packs (needs `requirements-full.txt`):

```bash
python3 indexer.py ./sample_room --out ./out --deep --export-docx --export-pptx
python3 indexer.py ./sample_room --out ./out_basic --dd-preset basic
python3 indexer.py ./sample_room --out ./out_custom --dd-config ./deal_taxonomy.json
```

`--dd-preset` accepts `mining` (default), `general`, `basic`, and the 14 sector packs listed above. `--dd-config` loads a local JSON file and overrides the preset. Example custom file:

```json
{
  "name": "Pilot deal",
  "mode": "primary",
  "sections": [
    {"name": "Alpha Bucket", "keywords": ["alpha", "board"]},
    {"name": "Beta Bucket", "keywords": ["beta", "tax"]}
  ]
}
```

Optional paths override the default `<out>/dd_readiness.docx` and `<out>/dd_readiness.pptx`.

### Confidential Info and investor redaction

PII audit and redaction stay on this computer. Original source files are never modified.

```bash
python3 indexer.py ./sample_room --out ./out --pii-audit --confidential-terms "Acme Mining, Jane Citizen"
python3 indexer.py ./sample_room --out ./out_flag --redact-mode flag --investor-out ./out_flag/investor_clean
python3 indexer.py ./sample_room --out ./out_redact --redact-mode redact --redact-ocr --confidential-terms "Acme Mining"
```

`--pii-audit` writes `redaction_audit.csv` and `redaction_audit.txt`. `--redact-mode flag` also builds a clean investor folder when `--investor-out` is set, omitting flagged files. `--redact-mode redact` writes `<out>/investor_redacted/` (or `--investor-out`) with matched terms stripped. Built-in detectors cover email addresses, Australian and international phone numbers, ABNs, TFNs, and bank BSB plus account numbers. Custom terms are comma or newline separated, case-insensitive, and may be multi-word names.

Text-layer PDFs are redacted with PyMuPDF so the underlying text is removed and covered with solid black boxes. Scanned PDFs need `--redact-ocr` and local Tesseract. Office and CSV copies replace matches with `[REDACTED]`. Legacy `.xls` and encrypted or corrupt files are quarantined for manual review instead of being copied into the investor folder.

Automated redaction should be paired with a quick human check of the redaction log, especially for logos or handwriting.

### Investor watermarking and Bates stamping

Watermarking and Bates stamps write only into the investor output folder. Originals stay unchanged.

```bash
python3 indexer.py ./sample_room --out ./out_stamp --watermark "CONFIDENTIAL - Bidder A - 2026-12-19 - DO NOT DISTRIBUTE"
python3 indexer.py ./sample_room --out ./out_stamp --watermark-bidder "Bidder A" --watermark-opacity 0.18
python3 indexer.py ./sample_room --out ./out_bates --bates-prefix "VDR-" --bates-start 1 --bates-digits 4
```

`--watermark-bidder NAME` builds `CONFIDENTIAL - NAME - YYYY-MM-DD - DO NOT DISTRIBUTE` when `--watermark` is not set. Opacity is clamped to `0.05..0.60`. PDF pages receive a translucent diagonal watermark and a bottom-right Bates number. `.docx`, `.xlsx`, and `.pptx` copies receive a header or footer confidentiality stamp. The run writes `bates_and_watermark_manifest.csv` and `.txt`. If PyMuPDF is missing, PDF stamping fails with a clear quarantine note and unstamped PDFs are not shipped as if they were stamped.

When combined with `--pii-audit --redact-mode redact`, redaction runs first. Watermarks and Bates numbers are applied afterwards, and stamped PDFs stay metadata-scrubbed.

### Clean VDR renumbering

```bash
python3 indexer.py ./sample_room --out ./out_vdr --normalize-vdr
python3 indexer.py ./sample_room --out ./out_vdr --normalize-vdr --vdr-out ./custom_vdr
python3 indexer.py ./sample_room --out ./out_full --pii-audit --redact-mode redact --watermark-bidder "Bidder A" --bates-prefix "VDR-" --normalize-vdr
```

`--normalize-vdr` writes `<out>/investor_vdr/` or `--vdr-out`. Relative `--vdr-out` paths resolve from the current directory. Files go into the active DD preset numbered folders, such as `01_Corporate_Governance/`, plus `99_Uncategorized/` when needed. Each file is renamed to `<section>.<item>_<Clean_Filename>.<ext>`. Copy clutter, illegal SharePoint characters, collisions, and empty names are normalized. `vdr_path_mapping.csv` and `.txt` list original path, VDR path, DD section, Bates range, redaction status, output hash, and notes. Quarantined files stay out of the clean VDR tree. Standalone `--normalize-vdr` also keeps legacy `.xls` and unreadable or corrupt PDFs out of that tree.

Tesseract discovery order is: `DATAROOM_TESSERACT_CMD`, then a bundled `tesseract` folder next to the executable or under PyInstaller `_MEIPASS` / `vendor/tesseract`, then the usual Windows install folders, then PATH. When a bundled binary is found, the app sets `TESSDATA_PREFIX` to its companion `tessdata` folder. The local app status badge reports PyMuPDF and Tesseract as Bundled, System, or Missing.

Source installs on Windows can still use a system Tesseract build. Add the install folder (often `C:\Program Files\Tesseract-OCR`) to PATH only when you are not using the bundled `.exe`. Restart the terminal or the Data-Room Indexer app after changing PATH.

### Local browser app

```bash
python3 app.py
# headless / CI:
python3 app.py --no-browser --port 8765
```

Opens `http://127.0.0.1:<port>/` (localhost only). Browse a folder, or drop files / a folder onto the page (or use Choose Files / Choose Folder). Choose a DD preset, or customize section names and keywords locally. Toggle deep mode, Confidential Info / PII Audit, Generate Auto-Redacted Investor Copy, OCR Redaction for Scanned PDFs, investor watermarking, Bates numbering, and clean VDR renumbering. Run a scan with live progress, view the report in-tab, download the audit log, and export DOCX or PPTX.

Dropped files are staged under `.upload_sessions/` next to the app. Paths are kept for DD classification and the folder tree. `..`, hidden names, and files outside the session directory are rejected. The next drop clears the previous session. Nothing is sent off the machine.

The embedded report keeps the folder tree visible at desktop and laptop widths. Below 700px the tree becomes a horizontal scroller so narrow layouts still reach every folder.

### Tkinter launcher

```bash
python3 launcher.py
```

Requires the standard-library `tkinter` module (`python3-tk` on Debian/Ubuntu).

### Windows exe and installer

On a Windows machine with Python 3.11+ (the `py` launcher is enough when `python` is not on PATH):

```bat
build_windows_exe.bat
```

This creates `.build_venv`, installs `requirements-full.txt` and PyInstaller, runs `dataroom_indexer.spec`, and writes `dist\DataRoomIndexer.exe`. The full extras always include PyMuPDF, Pillow, pytesseract, openpyxl, python-docx, python-pptx, pdfplumber, and pypdf, so PDF redaction, watermarking, Bates stamping, scan rendering, and Office parse/export work out of the box. Double-click the exe to launch the local browser app. The exe does not check for updates.

The build also stages portable Tesseract into `vendor\tesseract` when `C:\Program Files\Tesseract-OCR` (or the other standard install folders) is present. That folder is collected into the PyInstaller bundle and copied next to the exe. Pass `--skip-tesseract` to skip staging. If Tesseract is not installed on the build machine, the script prints a one-line note and still produces the exe.

Installer (also needs [Inno Setup 6](https://jrsoftware.org/isinfo.php) so `ISCC.exe` is on PATH or in the default install directory):

```bat
build_windows_installer.bat
```

That builds the exe, then compiles `installer/DataRoomIndexer.iss` to `dist\DataRoomIndexerSetup.exe`. When `vendor\tesseract` or `dist\tesseract` is present, Setup installs it to `{app}\tesseract`. The installed app is self-contained: PyMuPDF is inside the exe, and OCR uses the bundled Tesseract tree with no PATH edits. The installer is per-user (`%LOCALAPPDATA%\Programs\DataRoomIndexer`) and does not add an update check.

PyMuPDF is licensed under AGPL-3.0. Commercial distribution of a bundled Windows `.exe` or installer needs a compatible AGPL release or a separate Artifex commercial license.

Optional Authenticode signing. Leave these unset for an unsigned build:

| Variable | Purpose |
| --- | --- |
| `DATAROOM_SIGN_PFX` | Path to a `.pfx` code-signing certificate |
| `DATAROOM_SIGN_PASSWORD` | Password for that `.pfx` |
| `DATAROOM_SIGNTOOL` | Optional full path to `signtool.exe` (otherwise PATH, then the Windows SDK) |
| `DATAROOM_SIGN_TIMESTAMP` | Optional timestamp URL. Leave unset to sign with no network timestamp |

Signing runs only when `DATAROOM_SIGN_PFX` is set. A timestamp URL is used only when you set it, and only on the build machine. The installed app still makes no network calls.

These Windows build and sign steps are meant to be run on a Windows PC (Anthony's Dell). This repository does not invoke them during normal tests.

## Outputs

| File | Purpose |
|------|---------|
| `index.html` | Executive offline dashboard (folder tree, DD scorecard, chips, drawer, CSV/print, light/dark, DOCX/PPTX when served by the app) |
| `dd_gap_checklist.txt` | Active taxonomy gap status, with cross-topic hits listed separately from primary counts |
| `filename_report.txt` | Per-file restricted-term PASS/FAIL audit |
| `search_index.js` | Only with `--deep`. `window.DATAROOM_SEARCH_INDEX` for offline in-doc search |
| `dd_readiness.docx` | Optional executive DD summary, scorecard, audit flags, numbered index |
| `dd_readiness.pptx` | Optional slide pack of the same report |
| `redaction_audit.csv` | PII and confidential-term hits with path, location, category, and count |
| `redaction_audit.txt` | Human-readable PII audit, quarantine notes, and the human-check reminder |
| `investor_clean/` | Flag mode: copy of the room with flagged files omitted |
| `investor_redacted/` | Redact mode: mirrored tree with matched terms stripped |
| `investor_stamped/` | Watermark or Bates mode without redaction: stamped investor copies |
| `bates_and_watermark_manifest.csv` | Per-file Bates range, watermark text, stamp status, and SHA-256 |
| `bates_and_watermark_manifest.txt` | Human-readable Bates and watermark log |
| `investor_vdr/` | Numbered institutional VDR tree with normalized filenames |
| `vdr_path_mapping.csv` | Original path to normalized VDR path, Bates range, and output hash |
| `vdr_path_mapping.txt` | Human-readable VDR mapping |

Supported types: `.pdf`, `.xlsx`, `.xls`, `.csv`, `.pptx`, `.docx` (hidden paths and the `--out` folder are skipped).

`.xlsx` deep/lean text includes shared strings, inline strings, numeric cells, and cached formula strings (`t="str"`). Repeated sheet titles and identical header rows are stored once in `search_index.js`. With `openpyxl` installed, comments, named ranges, and sheet dimensions are included too. With `python-docx`, Word tables and headers/footers are included. With `pdfplumber`, multi-column text and tables are included. Legacy `.xls` stays `N/A (legacy .xls)`.

Default restricted terms: `confidential`, `privileged`, `draft`, `internal`, `NDA`.

## Acceptance tests

Run from the repo root after `pip install -r requirements.txt`. Fuller checks (rich parsers, Office export, upload, CRLF) need `requirements-full.txt` and `python3 -m unittest discover -s tests -v`.

### 1 - Full sample room (all six file types)

```bash
python3 indexer.py ./sample_room --out ./out
test -f ./out/index.html && test -f ./out/dd_gap_checklist.txt && test -f ./out/filename_report.txt
test ! -f ./out/search_index.js
```

### 2 - Offline HTML dashboard

Open `out/index.html` via `file://`. Confirm light/dark toggle, folder tree, DD scorecard, filter chips, row drawer, Export CSV, Print / Save PDF, column sort, and search - with no external assets. Export DOCX / Export PPTX from a `file://` page explain the local app or CLI command. They do not call an external host.

### 3 - Accurate counts and summaries

- `Board_Minutes_DRAFT.pdf` -> `3 pages`
- `2026_Financial_Model.xlsx` -> `2 sheets`
- `Feasibility_Study_Overview.pptx` -> `4 slides`
- `Monthly_Accounts.csv` -> `1 sheet / 10 rows`

### 4 - DD gaps - default mining preset, and basic preset for the legacy 5-section checklist

```bash
grep -E 'Taxonomy: Mining & Resources|04 Legal & Litigation: MISSING|08 ESG, Environment & Safety: MISSING' ./out/dd_gap_checklist.txt
python3 indexer.py ./sample_room --out ./out_basic --dd-preset basic
grep -E 'Legal: MISSING|ESG: MISSING|Missing Sections:.*Legal.*ESG' ./out_basic/dd_gap_checklist.txt
```

### 5 - Restricted filename defaults

```bash
grep -E 'FAIL \[draft\]:.*Board_Minutes_DRAFT|FAIL \[confidential\]:.*TermSheet_Confidential|FAIL \[NDA\]:.*Signed_NDA|PASS:.*2026_Financial_Model' ./out/filename_report.txt
```

### 6 - Corrupt PDF and legacy `.xls`

```bash
grep -F 'Unreadable / Encrypted' ./out/index.html
grep -F 'N/A (legacy .xls)' ./out/index.html
```

### 7 - `--restricted-terms` override

```bash
python3 indexer.py ./sample_room --out ./out_override --restricted-terms "secret,preliminary"
grep -F 'FAIL [preliminary]: 02_Financial/Preliminary_Budget.xlsx' ./out_override/filename_report.txt
```

### 8 - `--deep` full-text index

```bash
python3 indexer.py ./sample_room --out ./out_deep --deep
test -f ./out_deep/search_index.js
grep -F 'Search inside documents' ./out_deep/index.html
grep -E '04 Legal & Litigation: PRESENT.*Content' ./out_deep/dd_gap_checklist.txt
python3 indexer.py ./sample_room --out ./out_deep_basic --deep --dd-preset basic
grep -E 'Legal: PRESENT.*Content|ESG: PRESENT.*Content' ./out_deep_basic/dd_gap_checklist.txt
grep -F 'Scanned / No Text' ./out_deep/index.html
```

### 9 - Launcher and app wiring

```bash
python3 -c "import launcher, indexer; assert launcher.idx.run_indexer is indexer.run_indexer; print('launcher_ok')"
python3 -c "import app, indexer; assert app.idx.run_indexer is indexer.run_indexer; print('app_ok')"
```

### 10 - Local app scan (headless)

```bash
python3 app.py --no-browser --port 8765 &
# then POST /api/scan, poll /api/status, GET /view/index.html, GET /api/shutdown
```

### 11 - Automated roadmap tests

```bash
python3 -m pip install -r requirements-full.txt
python3 -m unittest discover -s tests -v
```

## Layout

```
dataroom_indexer/
├── indexer.py                    # CLI + library API (run_indexer, Office export)
├── taxonomy.py                   # Mining, General M&A, Basic, sector packs, and custom DD taxonomies
├── sector_presets.py             # Institutional multi-sector DD taxonomy packs
├── redaction.py                  # Offline PII detection, audit reports, investor redaction
├── watermark.py                  # Offline investor watermarking and Bates stamping
├── vdr.py                        # Offline VDR renumbering and filename normalization
├── app.py                        # Localhost browser UI (127.0.0.1), drag-and-drop
├── launcher.py                   # Optional Tkinter UI
├── dataroom_indexer.spec         # PyInstaller one-file windowed build
├── build_windows_exe.bat         # 1-click Windows exe builder (CRLF, py launcher fallback)
├── build_windows_installer.bat   # Exe + Inno Setup + optional signtool (CRLF)
├── installer/DataRoomIndexer.iss # Per-user installer, no update check
├── requirements.txt              # pypdf>=5.0.0
├── requirements-full.txt         # openpyxl, python-docx, pdfplumber, python-pptx, PyMuPDF, pytesseract, Pillow
├── vendor/tesseract/             # Optional portable Tesseract staged by the Windows build
├── tests/                        # Parser, export, upload, redaction, VDR, bundling, and script checks
├── README.md
├── CHANGELOG.md
└── sample_room/                  # Synthetic dummy data room
```
