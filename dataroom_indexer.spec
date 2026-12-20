# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for a one-file, windowed DataRoomIndexer.exe (Windows).
# Build with: build_windows_exe.bat  (or: pyinstaller --clean dataroom_indexer.spec)
# Install requirements-full.txt first so PyMuPDF, Office parsers, and OCR helpers are bundled.

from pathlib import Path

block_cipher = None

datas = []
binaries = []
hiddenimports = [
    'indexer',
    'taxonomy',
    'sector_presets',
    'redaction',
    'watermark',
    'vdr',
    'pypdf',
    'pypdf.generic',
    'tkinter',
    'tkinter.filedialog',
    'openpyxl',
    'docx',
    'pdfplumber',
    'pptx',
    'PIL',
    'PIL.Image',
    'lxml',
    'pdfminer',
    'pdfminer.high_level',
    'pymupdf',
    'fitz',
    'pytesseract',
]

try:
    from PyInstaller.utils.hooks import collect_all, collect_dynamic_libs
except Exception:
    collect_all = None
    collect_dynamic_libs = None


def _collect_package(name):
    if collect_all is None:
        return
    try:
        pkg_datas, pkg_binaries, pkg_hidden = collect_all(name)
    except Exception:
        return
    datas.extend(pkg_datas)
    binaries.extend(pkg_binaries)
    hiddenimports.extend(pkg_hidden)


if collect_all is not None:
    for package in (
        'openpyxl', 'docx', 'pdfplumber', 'pptx', 'PIL', 'lxml', 'pdfminer',
        'pypdf', 'pymupdf', 'fitz', 'pytesseract',
    ):
        _collect_package(package)

if collect_dynamic_libs is not None:
    for package in ('pymupdf', 'fitz'):
        try:
            binaries.extend(collect_dynamic_libs(package))
        except Exception:
            continue

spec_dir = Path(SPECPATH)
vendor_tesseract = spec_dir / 'vendor' / 'tesseract'
if vendor_tesseract.is_dir():
    datas.append((str(vendor_tesseract), 'tesseract'))

a = Analysis(
    ['app.py'],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name='DataRoomIndexer',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,  # --windowed
    disable_windowed_traceback=True,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
