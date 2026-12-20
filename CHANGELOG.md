# Changelog

## 3.5.0

- Added 14 institutional multi-sector DD taxonomy packs, bringing the catalog to 17 presets.
- Kept `mining` (default), `general`, and `basic` unchanged and backward-compatible.
- Wired every preset dynamically through the CLI `--dd-preset` choices, `/api/dd-presets`, the local app dropdown, and the Tkinter launcher.
- Sector packs include numbered DD sections plus filename and content keywords for auto-classification and `--normalize-vdr`.
- Windowed Windows `.exe` startup no longer hangs on a hidden traceback dialog. Fatal errors write `DATAROOM_INDEXER_LOG` or `%LOCALAPPDATA%\DataRoomIndexer\startup.log` and exit.
- The Windows smoke test waits up to 60 seconds, checks `/api/dd-presets`, and prints the startup log on failure.
- Original source files are never modified. Runtime stays 100% offline.

## 3.4.1

- Windows `.exe` and Inno Setup builds install `requirements-full.txt` and bundle PyMuPDF plus Office parsers.
- PyInstaller collects `pymupdf` / `fitz` native libraries, and includes `vendor/tesseract` when that folder is present.
- The app auto-detects bundled portable Tesseract and `tessdata`, so OCR does not need PATH edits.
- `/api/status` and the UI badge report PyMuPDF and Tesseract as Bundled, System, or Missing.
- Standalone `--normalize-vdr` quarantines legacy `.xls` and unreadable or corrupt PDFs.
- Original source files are never modified. Runtime stays 100% offline.

## 3.4.0

- Added offline investor watermarking with `--watermark`, `--watermark-bidder`, and `--watermark-opacity`.
- Added sequential PDF Bates stamping with `--bates-prefix`, `--bates-start`, and `--bates-digits`.
- Office investor copies receive header or footer confidentiality stamps for `.docx`, `.xlsx`, and `.pptx`.
- Writes `bates_and_watermark_manifest.csv` and `.txt` with Bates ranges, stamp status, and SHA-256 hashes.
- Added `--normalize-vdr` and `--vdr-out` for a numbered institutional VDR tree and `vdr_path_mapping.csv` / `.txt`.
- Combined runs redact first, then stamp and renumber investor copies so watermarks and Bates numbers stay intact.
- Original source files are never modified. Runtime stays 100% offline.

## 3.3.0

- Added confidential-info / PII audit and optional investor auto-redaction.

## 3.2.0

- Added 13-section DD presets, primary tags, and custom taxonomy editing.

## 3.1.0

- Added rich parsing, Office export, drag-and-drop, and the Windows installer.
