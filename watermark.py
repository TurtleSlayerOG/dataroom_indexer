"""Offline investor watermarking and Bates stamping. Never modifies originals."""
from __future__ import annotations

import csv
import hashlib
import shutil
from datetime import datetime
from pathlib import Path

import redaction as redact

STAMPED = "STAMPED"
OFFICE_HEADER_STAMPED = "OFFICE_HEADER_STAMPED"
SKIPPED_UNSUPPORTED = "SKIPPED_UNSUPPORTED"
QUARANTINED = "QUARANTINED"

DEFAULT_OPACITY = 0.18
MIN_OPACITY = 0.05
MAX_OPACITY = 0.60
DEFAULT_BATES_START = 1
DEFAULT_BATES_DIGITS = 4
OFFICE_STAMP_EXTS = {".docx", ".xlsx", ".pptx"}
PYMUPDF_MISSING = (
    "PyMuPDF is not installed. Install requirements-full.txt to watermark or Bates-stamp PDF files."
)
OFFICE_MISSING = {
    ".docx": "python-docx is not installed. Install requirements-full.txt to stamp .docx files.",
    ".xlsx": "openpyxl is not installed. Install requirements-full.txt to stamp .xlsx files.",
    ".pptx": "python-pptx is not installed. Install requirements-full.txt to stamp .pptx files.",
}


def _plain(text: str) -> str:
    if not text:
        return ""
    return (
        text.replace("\u2014", "-")
        .replace("\u2013", "-")
        .replace("\u2011", "-")
        .replace("\u2212", "-")
    )


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def clamp_opacity(value) -> float:
    try:
        opacity = float(value)
    except (TypeError, ValueError):
        opacity = DEFAULT_OPACITY
    if opacity < MIN_OPACITY:
        return MIN_OPACITY
    if opacity > MAX_OPACITY:
        return MAX_OPACITY
    return opacity


def resolve_watermark_text(
    watermark: str | None = None,
    bidder: str | None = None,
    today: str | None = None,
) -> str:
    explicit = _plain((watermark or "").strip())
    if explicit:
        return explicit
    name = _plain((bidder or "").strip())
    if not name:
        return ""
    day = today or datetime.now().strftime("%Y-%m-%d")
    return f"CONFIDENTIAL - {name} - {day} - DO NOT DISTRIBUTE"


def format_bates(prefix: str, number: int, digits: int) -> str:
    width = max(1, int(digits or DEFAULT_BATES_DIGITS))
    return f"{prefix}{int(number):0{width}d}"


def bates_range_label(start: str, end: str) -> str:
    if not start:
        return ""
    if not end or start == end:
        return start
    return f"{start} - {end}"


def pymupdf_module():
    return redact.pymupdf_module()


def _copy_file(src: Path, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dest)


def _clear_pdf_metadata(doc) -> None:
    redact._clear_pdf_metadata(doc)


def _pdf_page_count(path: Path) -> int:
    fitz = pymupdf_module()
    if fitz is None:
        return 0
    try:
        doc = fitz.open(str(path))
    except Exception:
        return 0
    try:
        if getattr(doc, "is_encrypted", False) or getattr(doc, "needs_pass", False):
            return 0
        return int(doc.page_count)
    finally:
        doc.close()


def stamp_pdf_file(
    path: Path,
    *,
    watermark_text: str = "",
    opacity: float = DEFAULT_OPACITY,
    bates_labels: list[str] | None = None,
) -> tuple[bool, str, int]:
    """Stamp a PDF copy in place. Returns (ok, reason, page_count)."""
    fitz = pymupdf_module()
    if fitz is None:
        return False, PYMUPDF_MISSING, 0
    try:
        doc = fitz.open(str(path))
    except Exception as exc:
        return False, f"Unreadable / Encrypted ({exc})", 0
    if getattr(doc, "is_encrypted", False) or getattr(doc, "needs_pass", False):
        doc.close()
        return False, "Unreadable / Encrypted", 0
    labels = list(bates_labels or [])
    opacity = clamp_opacity(opacity)
    tmp = path.with_suffix(path.suffix + ".stamp")
    try:
        for index, page in enumerate(doc):
            rect = page.rect
            if watermark_text:
                fontsize = max(16.0, min(rect.width, rect.height) / 14.0)
                max_width = min(rect.width, rect.height) * 0.92
                text_width = fitz.get_text_length(watermark_text, fontname="helv", fontsize=fontsize)
                if text_width > max_width and text_width > 0:
                    fontsize = max(9.0, fontsize * (max_width / text_width))
                    text_width = fitz.get_text_length(watermark_text, fontname="helv", fontsize=fontsize)
                pivot = fitz.Point(rect.width / 2.0, rect.height / 2.0)
                matrix = fitz.Matrix(45)
                start = fitz.Point(
                    max(18.0, (rect.width - text_width) / 2.0),
                    rect.height * 0.55,
                )
                page.insert_text(
                    start,
                    watermark_text,
                    fontsize=fontsize,
                    fontname="helv",
                    color=(0.35, 0.35, 0.35),
                    fill_opacity=opacity,
                    morph=(pivot, matrix),
                    overlay=True,
                )
            if index < len(labels):
                label = labels[index]
                fontsize = 9
                width = fitz.get_text_length(label, fontname="helv", fontsize=fontsize)
                x = max(18.0, rect.width - 18.0 - width)
                y = max(18.0, rect.height - 16.0)
                page.insert_text(
                    fitz.Point(x, y),
                    label,
                    fontsize=fontsize,
                    fontname="helv",
                    color=(0, 0, 0),
                    overlay=True,
                )
        _clear_pdf_metadata(doc)
        doc.save(str(tmp), garbage=4, deflate=True)
    except Exception as exc:
        return False, f"PDF stamp failed ({exc})", int(getattr(doc, "page_count", 0) or 0)
    finally:
        doc.close()
    if not tmp.exists():
        return False, "PDF stamp failed (output missing)", 0
    tmp.replace(path)
    return True, "", _pdf_page_count(path)


def stamp_docx(path: Path, watermark_text: str) -> tuple[bool, str]:
    docx = redact._load_optional("docx")
    if docx is None:
        return False, OFFICE_MISSING[".docx"]
    try:
        document = docx.Document(str(path))
        for section in document.sections:
            header = section.header
            footer = section.footer
            header_para = header.paragraphs[0] if header.paragraphs else header.add_paragraph()
            footer_para = footer.paragraphs[0] if footer.paragraphs else footer.add_paragraph()
            if watermark_text not in (header_para.text or ""):
                header_para.text = (
                    f"{header_para.text} | {watermark_text}" if header_para.text else watermark_text
                )
            if watermark_text not in (footer_para.text or ""):
                footer_para.text = (
                    f"{footer_para.text} | {watermark_text}" if footer_para.text else watermark_text
                )
        document.save(str(path))
        redact.scrub_metadata(path)
        return True, ""
    except Exception as exc:
        return False, f"DOCX stamp failed ({exc})"


def stamp_xlsx(path: Path, watermark_text: str) -> tuple[bool, str]:
    openpyxl = redact._load_optional("openpyxl")
    if openpyxl is None:
        return False, OFFICE_MISSING[".xlsx"]
    try:
        wb = openpyxl.load_workbook(str(path))
        for ws in wb.worksheets:
            ws.oddHeader.center.text = watermark_text
            ws.oddFooter.center.text = watermark_text
            ws.evenHeader.center.text = watermark_text
            ws.evenFooter.center.text = watermark_text
        wb.save(str(path))
        close = getattr(wb, "close", None)
        if close:
            close()
        redact.scrub_metadata(path)
        return True, ""
    except Exception as exc:
        return False, f"XLSX stamp failed ({exc})"


def stamp_pptx(path: Path, watermark_text: str) -> tuple[bool, str]:
    pptx = redact._load_optional("pptx")
    if pptx is None:
        return False, OFFICE_MISSING[".pptx"]
    try:
        from pptx.util import Inches, Pt
        prs = pptx.Presentation(str(path))
        for slide in prs.slides:
            box = slide.shapes.add_textbox(Inches(0.4), Inches(6.9), Inches(9.2), Inches(0.35))
            frame = box.text_frame
            frame.text = watermark_text
            for paragraph in frame.paragraphs:
                for run in paragraph.runs:
                    run.font.size = Pt(10)
                    run.font.bold = True
        prs.save(str(path))
        redact.scrub_metadata(path)
        return True, ""
    except Exception as exc:
        return False, f"PPTX stamp failed ({exc})"


def _office_count_label(path: Path) -> int:
    ext = path.suffix.lower()
    if ext == ".pdf":
        return _pdf_page_count(path)
    return 1 if path.is_file() else 0


def prepare_investor_copies(
    src: Path,
    files: list[Path],
    dest: Path,
    *,
    skip_rels: set[str] | None = None,
) -> list[dict]:
    """Copy source files into dest. Never writes to src."""
    skip_rels = skip_rels or set()
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True, exist_ok=True)
    records = []
    for path in files:
        rel = str(path.relative_to(src)).replace("\\", "/")
        record = {"rel": rel, "copied": False, "quarantine": ""}
        if rel in skip_rels:
            record["quarantine"] = "Omitted from investor copy."
            records.append(record)
            continue
        target = dest / path.relative_to(src)
        try:
            _copy_file(path, target)
            record["copied"] = True
        except Exception as exc:
            record["quarantine"] = f"Copy failed ({exc})"
        records.append(record)
    return records


def stamp_investor_tree(
    investor_dir: Path,
    rels: list[str],
    *,
    watermark_text: str = "",
    opacity: float = DEFAULT_OPACITY,
    bates_prefix: str = "",
    bates_start: int = DEFAULT_BATES_START,
    bates_digits: int = DEFAULT_BATES_DIGITS,
    scrub: bool = True,
) -> dict:
    """Watermark and Bates-stamp files already copied into investor_dir."""
    watermark_text = _plain(watermark_text or "")
    opacity = clamp_opacity(opacity)
    prefix = bates_prefix or ""
    want_bates = bool(prefix)
    want_watermark = bool(watermark_text)
    records: list[dict] = []
    notes: list[str] = []
    if (want_bates or want_watermark) and pymupdf_module() is None:
        notes.append(PYMUPDF_MISSING)
    next_bates = int(bates_start or DEFAULT_BATES_START)
    ordered = sorted(rels, key=lambda item: item.lower())
    for rel in ordered:
        path = investor_dir / rel
        ext = Path(rel).suffix.lower()
        record = {
            "rel": rel,
            "output_path": str(path) if path.is_file() else "",
            "page_count": 0,
            "bates_start": "",
            "bates_end": "",
            "bates_range": "",
            "watermark": watermark_text,
            "opacity": opacity if want_watermark else "",
            "status": SKIPPED_UNSUPPORTED,
            "sha256": "",
            "note": "",
        }
        if not path.is_file():
            record["status"] = QUARANTINED
            record["note"] = "Investor copy is missing."
            records.append(record)
            continue
        if ext == ".pdf":
            if pymupdf_module() is None:
                record["status"] = QUARANTINED
                record["note"] = PYMUPDF_MISSING
                try:
                    path.unlink()
                except OSError:
                    pass
                records.append(record)
                continue
            pages = _pdf_page_count(path)
            if pages <= 0:
                record["status"] = QUARANTINED
                record["note"] = "Unreadable / Encrypted PDF requires manual review."
                try:
                    path.unlink()
                except OSError:
                    pass
                records.append(record)
                continue
            labels = []
            if want_bates:
                labels = [
                    format_bates(prefix, next_bates + offset, bates_digits)
                    for offset in range(pages)
                ]
            ok, reason, pages = stamp_pdf_file(
                path,
                watermark_text=watermark_text if want_watermark else "",
                opacity=opacity,
                bates_labels=labels,
            )
            if not ok:
                record["status"] = QUARANTINED
                record["note"] = reason
                if path.exists():
                    path.unlink()
                records.append(record)
                continue
            if scrub:
                redact.scrub_metadata(path)
            record["page_count"] = pages
            if labels:
                record["bates_start"] = labels[0]
                record["bates_end"] = labels[-1]
                record["bates_range"] = bates_range_label(labels[0], labels[-1])
                next_bates += pages
            record["status"] = STAMPED
            record["sha256"] = sha256_file(path)
            record["output_path"] = str(path)
            records.append(record)
            continue
        if want_watermark and ext in OFFICE_STAMP_EXTS:
            if ext == ".docx":
                ok, reason = stamp_docx(path, watermark_text)
            elif ext == ".xlsx":
                ok, reason = stamp_xlsx(path, watermark_text)
            else:
                ok, reason = stamp_pptx(path, watermark_text)
            if not ok:
                record["status"] = QUARANTINED
                record["note"] = reason
                if path.exists():
                    path.unlink()
                records.append(record)
                continue
            if scrub:
                redact.scrub_metadata(path)
            record["status"] = OFFICE_HEADER_STAMPED
            record["page_count"] = _office_count_label(path)
            record["sha256"] = sha256_file(path)
            records.append(record)
            continue
        if want_watermark or want_bates:
            record["status"] = SKIPPED_UNSUPPORTED
            record["note"] = "Watermark and Bates stamps apply to PDF and Office files."
            if scrub:
                redact.scrub_metadata(path)
            record["page_count"] = _office_count_label(path)
            record["sha256"] = sha256_file(path) if path.is_file() else ""
            records.append(record)
            continue
        record["status"] = SKIPPED_UNSUPPORTED
        record["sha256"] = sha256_file(path)
        records.append(record)
    stamped = [item for item in records if item["status"] in {STAMPED, OFFICE_HEADER_STAMPED}]
    bates_values = [item["bates_start"] for item in records if item.get("bates_start")]
    bates_ends = [item["bates_end"] for item in records if item.get("bates_end")]
    overall = ""
    if bates_values and bates_ends:
        overall = bates_range_label(bates_values[0], bates_ends[-1])
    return {
        "records": records,
        "by_rel": {item["rel"]: item for item in records},
        "notes": notes,
        "stamped_count": len(stamped),
        "pdf_stamped": sum(1 for item in records if item["status"] == STAMPED),
        "office_stamped": sum(1 for item in records if item["status"] == OFFICE_HEADER_STAMPED),
        "quarantined": [item for item in records if item["status"] == QUARANTINED],
        "bates_range": overall,
        "watermark": watermark_text,
        "opacity": opacity,
        "bates_prefix": prefix,
    }


MANIFEST_FIELDS = [
    "Original Path",
    "Investor Path",
    "Page Count",
    "Bates Start",
    "Bates End",
    "Bates Range",
    "Watermark",
    "Opacity",
    "Status",
    "SHA-256",
    "Notes",
]


def write_stamp_manifests(out_dir: Path, investor_dir: Path | None, result: dict) -> None:
    rows = []
    for item in result.get("records") or []:
        rows.append({
            "Original Path": item.get("rel") or "",
            "Investor Path": item.get("output_path") or "",
            "Page Count": item.get("page_count") or 0,
            "Bates Start": item.get("bates_start") or "",
            "Bates End": item.get("bates_end") or "",
            "Bates Range": item.get("bates_range") or "",
            "Watermark": item.get("watermark") or "",
            "Opacity": item.get("opacity") if item.get("opacity") != "" else "",
            "Status": item.get("status") or "",
            "SHA-256": item.get("sha256") or "",
            "Notes": item.get("note") or "",
        })
    csv_path = out_dir / "bates_and_watermark_manifest.csv"
    txt_path = out_dir / "bates_and_watermark_manifest.txt"
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=MANIFEST_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    lines = [
        "Bates and watermark manifest",
        "=" * 40,
        f"Watermark: {result.get('watermark') or '(none)'}",
        f"Bates range: {result.get('bates_range') or '(none)'}",
        f"Stamped files: {result.get('stamped_count') or 0}",
        "",
    ]
    for note in result.get("notes") or []:
        lines.append(note)
    if result.get("notes"):
        lines.append("")
    for item in result.get("records") or []:
        lines.append(
            f"{item.get('rel')}: {item.get('status')} "
            f"{item.get('bates_range') or ''} pages={item.get('page_count') or 0} "
            f"sha256={item.get('sha256') or ''}".strip()
        )
        if item.get("note"):
            lines.append(f"  {item['note']}")
    txt_path.write_text(_plain("\n".join(lines) + "\n"), encoding="utf-8")
    if investor_dir and investor_dir.is_dir():
        shutil.copy2(csv_path, investor_dir / "bates_and_watermark_manifest.csv")
        shutil.copy2(txt_path, investor_dir / "bates_and_watermark_manifest.txt")
        _append_investor_manifest(investor_dir, result)


def _append_investor_manifest(investor_dir: Path, result: dict) -> None:
    candidates = [
        investor_dir / "investor_redacted_manifest.txt",
        investor_dir / "investor_manifest.txt",
        investor_dir / "quarantined_files.txt",
    ]
    target = None
    for path in candidates:
        if path.is_file():
            target = path
            break
    if target is None:
        target = investor_dir / "investor_manifest.txt"
        existing = "Investor copy\n" + ("=" * 40) + "\n"
    else:
        existing = target.read_text(encoding="utf-8")
        if not existing.endswith("\n"):
            existing += "\n"
    extra = [
        "",
        "Bates and watermark",
        "=" * 40,
        f"Watermark: {result.get('watermark') or '(none)'}",
        f"Bates range: {result.get('bates_range') or '(none)'}",
        f"Stamped files: {result.get('stamped_count') or 0}",
        "",
    ]
    for item in result.get("records") or []:
        extra.append(
            f"{item.get('rel')}: {item.get('status')} {item.get('bates_range') or ''}".strip()
        )
    target.write_text(_plain(existing + "\n".join(extra) + "\n"), encoding="utf-8")
