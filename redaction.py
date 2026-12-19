"""Offline confidential-info detection and investor redaction. No network."""
from __future__ import annotations

import csv
import io
import os
import re
import shutil
import sys
import zipfile
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path

REDACTED = "[REDACTED]"
PII_CATEGORIES = ("email", "phone", "abn", "tfn", "bank", "custom")
DEFAULT_CATEGORIES = list(PII_CATEGORIES)
HUMAN_CHECK_NOTICE = (
    "Automated redaction should be paired with a quick human check of the "
    "redaction log, especially for logos or handwriting."
)
PYMUPDF_MISSING = (
    "PyMuPDF is not installed. Install requirements-full.txt to auto-redact PDF files."
)
TESSERACT_MISSING = (
    "Local Tesseract OCR is not installed. Scanned PDFs were quarantined for manual review. "
    "Install Tesseract and requirements-full.txt to enable OCR redaction."
)
OFFICE_MISSING = {
    ".docx": "python-docx is not installed. Install requirements-full.txt to redact .docx files.",
    ".xlsx": "openpyxl is not installed. Install requirements-full.txt to redact .xlsx files.",
    ".pptx": "python-pptx is not installed. Install requirements-full.txt to redact .pptx files.",
}

EMAIL_RE = re.compile(
    r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"
)
EMAIL_WRAP_RE = re.compile(
    r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]*"
    r"(?:-\s*[\r\n]+\s*|\s*[\r\n]+\s*)"
    r"[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"
)
# Australian mobiles, landlines, 1300/1800, formatted 13 numbers, and +61 forms.
# Bare 6-digit 13xxxx values are excluded so financial amounts are not treated as phones.
AU_PHONE_RE = re.compile(
    r"(?<![\d.$])(?:"
    r"\+61[\s\-]?(?:\(?0\)?[\s\-]?)?[2-478](?:[\s\-]?\d){8}"
    r"|0[2-478](?:[\s\-]?\d){8}"
    r"|04(?:[\s\-]?\d){8}"
    r"|1[38]00(?:[\s\-]?\d){6}"
    r"|13[\s\-]\d{2}[\s\-]?\d{2}"
    r")(?!\d)(?!\.\d)"
)
LABELLED_PHONE_RE = re.compile(
    r"(?i)\b(?:phone|tel(?:ephone)?|call|mobile|mob|ph)\b[:\s#]*"
    r"(\+?\d[\d\s\-]{4,16}\d)(?!\.\d)"
)
INTL_PHONE_RE = re.compile(
    r"(?<![\d.$])\+(?:[1-9]\d{0,2})(?:[\s\-]?\(?\d{1,4}\)?){2,6}(?!\d)(?!\.\d)"
)
ABN_RE = re.compile(r"(?<!\d)(\d{2}[\s\-]?\d{3}[\s\-]?\d{3}[\s\-]?\d{3})(?!\d)(?!\.\d)")
TFN_RE = re.compile(r"(?<!\d)(\d{3}[\s\-]?\d{3}[\s\-]?\d{2,3})(?!\d)(?!\.\d)")
LABELLED_TFN_RE = re.compile(
    r"(?i)\b(?:TFN|Tax\s+File\s+Number)\b[:\s,#]*"
    r"(\d{3}[\s\-]?\d{3}[\s\-]?\d{2,3}|\d{8,9})(?!\d)"
)
BANK_BSB_ACCOUNT_RE = re.compile(
    r"(?i)\bBSB[:\s]*\d{3}[\s\-]?\d{3}"
    r"(?:[\s,;/|]+(?:(?:Account|Acc(?:oun)?t|A/?C)(?:\s*(?:No\.?|Number|#))?)?[:\s#]*)?"
    r"(?:\d{5,10})?"
)
BANK_ACCOUNT_THEN_BSB_RE = re.compile(
    r"(?i)\b(?:Account|Acc(?:oun)?t|A/?C)(?:\s*(?:No\.?|Number|#))?[:\s#]*\d{5,10}"
    r"[^\d]{0,24}BSB[:\s]*\d{3}[\s\-]?\d{3}"
)
BANK_ACCOUNT_LABEL_RE = re.compile(
    r"(?i)\b(?:Account|Acc(?:oun)?t|A/?C)(?:\s*(?:No\.?|Number|#))?[:\s#]*\d{5,10}\b"
)
BANK_CONTEXT_BSB_ACCOUNT_RE = re.compile(
    r"(?i)\b(?:refund\s+account|bank\s+account|account(?:\s*(?:number|no\.?|num))?|"
    r"acct|a/?c|bank|bsb)\b[:\s#]*"
    r"\d{3}[-\s]?\d{3}[\s\-]+\d{6,10}\b"
)
BSB_HYPHEN_RE = re.compile(r"(?<!\d)(\d{3}-\d{3})(?!\d)")
TFN_LABEL_RE = re.compile(r"(?i)\b(?:TFN|Tax\s+File\s+Number)\b")
ROW_LABEL_RE = re.compile(
    r"(?i)^\s*(?:refund\s+account|bank\s+account|account(?:\s*(?:number|no\.?|num|name))?|"
    r"acct|a/?c|bsb|tfn|tax\s+file\s+number|abn|bank)\s*:?\s*$"
)
W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
W_P = f"{{{W_NS}}}p"
W_T = f"{{{W_NS}}}t"
META_SCRUB_FIELDS = (
    "author", "creator", "producer", "title", "subject", "keywords",
    "lastModifiedBy", "last_modified_by", "comments", "category",
    "description", "identifier", "contentStatus",
)

ABN_WEIGHTS = (10, 1, 3, 5, 7, 9, 11, 13, 15, 17, 19)
TFN_WEIGHTS_8 = (10, 7, 8, 4, 6, 3, 5, 1)
TFN_WEIGHTS_9 = (1, 4, 3, 7, 5, 8, 6, 9, 10)


def _load_optional(name: str):
    try:
        return __import__(name)
    except Exception:
        return None


def _plain(text: str) -> str:
    if not text:
        return ""
    return (
        text.replace("\u2014", "-")
        .replace("\u2013", "-")
        .replace("\u2011", "-")
        .replace("\u2212", "-")
    )


def parse_terms(raw: str | list[str] | None) -> list[str]:
    """Split comma or newline separated confidential terms. Longest first."""
    if raw is None:
        return []
    if isinstance(raw, (list, tuple)):
        bits = [str(item) for item in raw]
    else:
        bits = re.split(r"[\n,]+", str(raw))
    seen: set[str] = set()
    terms: list[str] = []
    for bit in bits:
        term = re.sub(r"\s+", " ", bit).strip()
        key = term.casefold()
        if not term or key in seen:
            continue
        seen.add(key)
        terms.append(term)
    terms.sort(key=lambda item: (-len(item), item.casefold()))
    return terms


def normalize_categories(categories: list[str] | tuple[str, ...] | None) -> list[str]:
    if not categories:
        return list(DEFAULT_CATEGORIES)
    out = []
    for item in categories:
        key = str(item).strip().lower()
        if key in PII_CATEGORIES and key not in out:
            out.append(key)
    return out or list(DEFAULT_CATEGORIES)


def _digits(text: str) -> str:
    return re.sub(r"\D", "", text or "")


def valid_abn(value: str) -> bool:
    digits = _digits(value)
    if len(digits) != 11 or not digits.isdigit():
        return False
    nums = [int(ch) for ch in digits]
    nums[0] -= 1
    total = sum(n * w for n, w in zip(nums, ABN_WEIGHTS))
    return total % 89 == 0


def valid_tfn(value: str) -> bool:
    digits = _digits(value)
    if len(digits) not in (8, 9) or not digits.isdigit():
        return False
    weights = TFN_WEIGHTS_9 if len(digits) == 9 else TFN_WEIGHTS_8
    total = sum(int(ch) * w for ch, w in zip(digits, weights))
    return total % 11 == 0


def _phone_ok(value: str, labelled: bool = False) -> bool:
    digits = _digits(value)
    if value.strip().startswith("+"):
        return 8 <= len(digits) <= 15
    if digits.startswith("61"):
        return 10 <= len(digits) <= 12
    if labelled:
        return 6 <= len(digits) <= 12
    if digits.startswith("13") and len(digits) == 6 and re.search(r"[\s\-]", value or ""):
        return True
    return 8 <= len(digits) <= 12


def normalize_wrapped_text(text: str) -> str:
    """Join line-wrapped emails and hyphenated line breaks for detection."""
    blob = text or ""

    def _join_email(match: re.Match) -> str:
        raw = re.sub(r"-\s*[\r\n]+\s*", "", match.group(0))
        return re.sub(r"\s+", "", raw)

    blob = EMAIL_WRAP_RE.sub(_join_email, blob)
    blob = re.sub(r"(\w)-\s*[\r\n]+\s*(\w)", r"\1\2", blob)
    return blob


def wrapped_email_fragments(text: str) -> list[str]:
    fragments: list[str] = []
    for match in EMAIL_WRAP_RE.finditer(text or ""):
        raw = match.group(0)
        parts = [part.strip(" -\t") for part in re.split(r"[\r\n]+", raw) if part.strip(" -\t")]
        fragments.extend(parts)
        joined = normalize_wrapped_text(raw)
        if joined:
            fragments.append(joined)
    return fragments


class Detector:
    """Toggleable stdlib regex detectors plus custom confidential terms."""

    def __init__(
        self,
        categories: list[str] | None = None,
        custom_terms: str | list[str] | None = None,
    ) -> None:
        self.categories = normalize_categories(categories)
        self.custom_terms = parse_terms(custom_terms)
        if self.custom_terms and "custom" not in self.categories:
            self.categories.append("custom")
        self._custom_res = [
            re.compile(rf"(?<![A-Za-z0-9]){re.escape(term)}(?![A-Za-z0-9])", re.IGNORECASE)
            for term in self.custom_terms
        ]

    def find(self, text: str) -> list[dict]:
        blob = text or ""
        hits: list[dict] = []
        occupied: list[tuple[int, int]] = []

        def _add_span(category: str, start: int, end: int, value: str) -> None:
            if start < 0 or end <= start:
                return
            if any(not (end <= a or start >= b) for a, b in occupied):
                return
            occupied.append((start, end))
            hits.append({
                "category": category,
                "match": value,
                "start": start,
                "end": end,
            })

        def _add(category: str, match: re.Match, value: str | None = None) -> None:
            _add_span(category, match.start(), match.end(), value if value is not None else match.group(0))

        if "email" in self.categories:
            for match in EMAIL_WRAP_RE.finditer(blob):
                joined = normalize_wrapped_text(match.group(0))
                _add("email", match, joined)
            for match in EMAIL_RE.finditer(blob):
                _add("email", match)
            normalized = normalize_wrapped_text(blob)
            if normalized != blob:
                for match in EMAIL_RE.finditer(normalized):
                    if not any(hit["category"] == "email" and hit["match"] == match.group(0) for hit in hits):
                        hits.append({
                            "category": "email",
                            "match": match.group(0),
                            "start": 0,
                            "end": 0,
                        })
        if "abn" in self.categories:
            for match in ABN_RE.finditer(blob):
                if valid_abn(match.group(1)):
                    _add("abn", match, match.group(1))
        if "tfn" in self.categories:
            for match in LABELLED_TFN_RE.finditer(blob):
                _add("tfn", match, match.group(0))
            for match in TFN_RE.finditer(blob):
                if valid_tfn(match.group(1)):
                    _add("tfn", match, match.group(1))
        if "bank" in self.categories:
            for match in BANK_BSB_ACCOUNT_RE.finditer(blob):
                _add("bank", match)
            for match in BANK_ACCOUNT_THEN_BSB_RE.finditer(blob):
                _add("bank", match)
            for match in BANK_ACCOUNT_LABEL_RE.finditer(blob):
                _add("bank", match)
            for match in BANK_CONTEXT_BSB_ACCOUNT_RE.finditer(blob):
                _add("bank", match)
            for match in BSB_HYPHEN_RE.finditer(blob):
                _add("bank", match, match.group(1))
        if "phone" in self.categories:
            for match in LABELLED_PHONE_RE.finditer(blob):
                number = match.group(1)
                if _phone_ok(number, labelled=True):
                    _add("phone", match, match.group(0))
            for match in AU_PHONE_RE.finditer(blob):
                if _phone_ok(match.group(0)):
                    _add("phone", match)
            for match in INTL_PHONE_RE.finditer(blob):
                if _phone_ok(match.group(0)):
                    _add("phone", match)
        if "custom" in self.categories:
            for cre in self._custom_res:
                for match in cre.finditer(blob):
                    _add("custom", match)
        hits.sort(key=lambda item: (item["start"], item["end"]))
        return hits

    def find_with_normalized(self, text: str) -> list[dict]:
        hits = self.find(text)
        normalized = normalize_wrapped_text(text or "")
        if normalized != (text or ""):
            for hit in self.find(normalized):
                if not any(existing["category"] == hit["category"] and existing["match"] == hit["match"] for existing in hits):
                    hits.append(hit)
        return hits

    def redact_text(self, text: str) -> str:
        blob = text or ""
        hits = [hit for hit in self.find(blob) if hit["end"] > hit["start"]]
        if hits:
            parts: list[str] = []
            cursor = 0
            for hit in hits:
                parts.append(blob[cursor:hit["start"]])
                parts.append(REDACTED)
                cursor = hit["end"]
            parts.append(blob[cursor:])
            blob = "".join(parts)
        return blob

    def match_strings(self, text: str) -> list[str]:
        seen: set[str] = set()
        out: list[str] = []
        for hit in self.find_with_normalized(text):
            value = hit["match"]
            key = value.casefold()
            if key in seen:
                continue
            seen.add(key)
            out.append(value)
        for fragment in wrapped_email_fragments(text):
            key = fragment.casefold()
            if key not in seen:
                seen.add(key)
                out.append(fragment)
        return out


def pymupdf_module():
    mod = _load_optional("pymupdf")
    if mod is not None:
        return mod
    return _load_optional("fitz")


def _tesseract_names() -> tuple[str, ...]:
    if os.name == "nt":
        return ("tesseract.exe", "tesseract")
    return ("tesseract", "tesseract.exe")


def _existing_file(path: Path | str | None) -> Path | None:
    if not path:
        return None
    candidate = Path(path)
    try:
        if candidate.is_file():
            return candidate.resolve()
    except OSError:
        return None
    return None


def _tessdata_dir(binary: Path) -> Path | None:
    for folder in (binary.parent / "tessdata", binary.parent.parent / "tessdata"):
        try:
            if folder.is_dir():
                return folder.resolve()
        except OSError:
            continue
    return None


def _unique_paths(paths: list[Path]) -> list[Path]:
    seen: set[str] = set()
    out: list[Path] = []
    for path in paths:
        key = str(path)
        if key in seen:
            continue
        seen.add(key)
        out.append(path)
    return out


def _repo_root() -> Path:
    return Path(__file__).resolve().parent


def _runtime_roots() -> list[Path]:
    roots: list[Path] = []
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        roots.append(exe_dir)
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            roots.append(Path(meipass))
        roots.append(exe_dir / "_internal")
    roots.append(_repo_root())
    return _unique_paths(roots)


def _bundled_tesseract_folders() -> list[Path]:
    folders: list[Path] = []
    for root in _runtime_roots():
        folders.extend((
            root / "tesseract",
            root / "_internal" / "tesseract",
            root / "vendor" / "tesseract",
        ))
    return _unique_paths(folders)


def _is_bundled_tesseract(path: Path) -> bool:
    try:
        resolved = path.resolve()
    except OSError:
        resolved = path
    for folder in _bundled_tesseract_folders():
        try:
            resolved.relative_to(folder.resolve())
            return True
        except (OSError, ValueError):
            continue
    return False


def _first_existing(candidates: list[Path]) -> Path | None:
    for candidate in candidates:
        found = _existing_file(candidate)
        if found is not None:
            return found
    return None


def _bundled_tesseract_candidates() -> list[Path]:
    names = _tesseract_names()
    candidates: list[Path] = []
    for folder in _bundled_tesseract_folders():
        for name in names:
            candidates.append(folder / name)
    return candidates


def _windows_tesseract_candidates() -> list[Path]:
    names = ("tesseract.exe", "tesseract")
    folders = [
        Path(r"C:\Program Files\Tesseract-OCR"),
        Path(r"C:\Program Files (x86)\Tesseract-OCR"),
    ]
    program_files = os.environ.get("ProgramFiles") or os.environ.get("PROGRAMFILES")
    program_files_x86 = os.environ.get("ProgramFiles(x86)") or os.environ.get("PROGRAMFILES(X86)")
    local_app = os.environ.get("LOCALAPPDATA")
    if program_files:
        folders.append(Path(program_files) / "Tesseract-OCR")
    if program_files_x86:
        folders.append(Path(program_files_x86) / "Tesseract-OCR")
    if local_app:
        folders.append(Path(local_app) / "Programs" / "Tesseract-OCR")
    candidates: list[Path] = []
    for folder in _unique_paths(folders):
        for name in names:
            candidates.append(folder / name)
    return candidates


def find_tesseract_binary() -> dict:
    """Locate Tesseract without requiring the user to edit PATH.

    Search order:
    1. DATAROOM_TESSERACT_CMD
    2. Bundled folders next to the exe, PyInstaller _MEIPASS, or vendor/tesseract
    3. Standard Windows install paths
    4. System PATH
    """
    override = (os.environ.get("DATAROOM_TESSERACT_CMD") or "").strip()
    found = _existing_file(override) if override else None
    source = ""
    if found is not None:
        source = "bundled" if _is_bundled_tesseract(found) else "system"
    if found is None:
        found = _first_existing(_bundled_tesseract_candidates())
        if found is not None:
            source = "bundled"
    if found is None:
        found = _first_existing(_windows_tesseract_candidates())
        if found is not None:
            source = "system"
    if found is None:
        which = shutil.which("tesseract") or shutil.which("tesseract.exe")
        found = _existing_file(which) if which else None
        if found is not None:
            source = "bundled" if _is_bundled_tesseract(found) else "system"
    if found is None:
        return {"path": "", "source": "missing", "tessdata": "", "label": "Missing"}
    tessdata = _tessdata_dir(found)
    label = "Bundled" if source == "bundled" else "System"
    return {
        "path": str(found),
        "source": source,
        "tessdata": str(tessdata) if tessdata is not None else "",
        "label": label,
    }


def configure_tesseract() -> dict:
    """Point pytesseract at the discovered binary and tessdata folder."""
    info = find_tesseract_binary()
    path = info.get("path") or ""
    if path:
        pytesseract = _load_optional("pytesseract")
        if pytesseract is not None:
            pytesseract.pytesseract.tesseract_cmd = path
        tessdata = info.get("tessdata") or ""
        if tessdata:
            os.environ["TESSDATA_PREFIX"] = tessdata
    return info


def pymupdf_capability() -> dict:
    if pymupdf_module() is None:
        return {"available": False, "source": "missing", "label": "Missing"}
    source = "bundled" if getattr(sys, "frozen", False) else "system"
    return {
        "available": True,
        "source": source,
        "label": "Bundled" if source == "bundled" else "System",
    }


def tesseract_capability() -> dict:
    info = configure_tesseract()
    available = tesseract_available()
    source = info.get("source") or "missing"
    if not available:
        source = "missing"
    label = {"bundled": "Bundled", "system": "System"}.get(source, "Missing")
    return {
        "available": available,
        "source": source,
        "label": label,
        "path": info.get("path") or "",
        "tessdata": info.get("tessdata") or "",
    }


def capability_status() -> dict:
    return {
        "pymupdf": pymupdf_capability(),
        "tesseract": tesseract_capability(),
    }


def tesseract_available() -> bool:
    configure_tesseract()
    pytesseract = _load_optional("pytesseract")
    if pytesseract is None:
        return False
    try:
        pytesseract.get_tesseract_version()
        return True
    except Exception:
        return False


configure_tesseract()


def pillow_available() -> bool:
    return _load_optional("PIL") is not None


def _local(tag: str) -> str:
    return tag.split("}")[-1]


def _xml_text(data: bytes) -> str:
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        return ""
    bits = [el.text.strip() for el in root.iter() if el.text and el.text.strip()]
    return " ".join(bits)


def extract_located_text(path: Path, ocr: bool = False) -> tuple[list[tuple[str, str]], str]:
    """Return ([(location, text), ...], warning). Never raises."""
    ext = path.suffix.lower()
    try:
        if ext == ".csv":
            return _extract_csv(path), ""
        if ext == ".xlsx":
            return _extract_xlsx(path), ""
        if ext == ".docx":
            return _extract_docx(path), ""
        if ext == ".pptx":
            return _extract_pptx(path), ""
        if ext == ".pdf":
            return _extract_pdf(path, ocr=ocr)
        if ext == ".xls":
            return [], "Legacy .xls requires manual review."
    except Exception as exc:
        return [], f"Unreadable / Encrypted ({exc})"
    return [], "Unsupported file type."


def _extract_csv(path: Path) -> list[tuple[str, str]]:
    rows: list[tuple[str, str]] = []
    with path.open(newline="", encoding="utf-8", errors="replace") as fh:
        for i, row in enumerate(csv.reader(fh), 1):
            rows.append((f"row {i}", ", ".join(row)))
    return rows


def _xlsx_cell_text(value) -> str:
    if value is None or isinstance(value, bool):
        return ""
    if isinstance(value, float):
        text = str(value)
        return text[:-2] if text.endswith(".0") else text
    return str(value)


def _xlsx_header_footer_texts(ws) -> list[tuple[str, str]]:
    located: list[tuple[str, str]] = []
    for attr in ("oddHeader", "oddFooter", "evenHeader", "evenFooter", "firstHeader", "firstFooter"):
        header = getattr(ws, attr, None)
        if header is None:
            continue
        for side in ("left", "center", "right"):
            part = getattr(header, side, None)
            text = getattr(part, "text", None) if part is not None else None
            if text:
                located.append((f"sheet {ws.title} {attr} {side}", str(text)))
    return located


def _office_core_texts(props, prefix: str) -> list[tuple[str, str]]:
    located: list[tuple[str, str]] = []
    if props is None:
        return located
    for field in (
        "author", "creator", "last_modified_by", "lastModifiedBy", "comments",
        "title", "subject", "keywords", "category", "description", "identifier",
    ):
        value = getattr(props, field, None)
        if value:
            located.append((f"{prefix} {field}", str(value)))
    return located


def _extract_xlsx(path: Path) -> list[tuple[str, str]]:
    openpyxl = _load_optional("openpyxl")
    located: list[tuple[str, str]] = []
    if openpyxl is not None:
        wb = openpyxl.load_workbook(str(path), data_only=False, read_only=False)
        try:
            located.extend(_office_core_texts(getattr(wb, "properties", None), "workbook metadata"))
            defined = getattr(wb, "defined_names", None)
            if defined is not None:
                try:
                    items = list(defined.values())
                except Exception:
                    items = []
                for defn in items:
                    name = str(getattr(defn, "name", "") or "")
                    attr = str(getattr(defn, "attr_text", "") or "")
                    blob = " ".join(bit for bit in (name, attr) if bit)
                    if blob:
                        located.append((f"defined name {name or 'unnamed'}", blob))
            for ws in wb.worksheets:
                located.extend(_xlsx_header_footer_texts(ws))
                for row in ws.iter_rows():
                    values: list[str] = []
                    row_no = None
                    for cell in row:
                        if row_no is None:
                            row_no = cell.row
                        text = _xlsx_cell_text(cell.value)
                        if text:
                            values.append(text)
                        comment = getattr(cell, "comment", None)
                        if comment is not None and getattr(comment, "text", None):
                            located.append((f"sheet {ws.title} comment {cell.coordinate}", str(comment.text)))
                    if values:
                        located.append((f"sheet {ws.title} row {row_no}", " ".join(values)))
        finally:
            close = getattr(wb, "close", None)
            if close:
                close()
        return located
    with zipfile.ZipFile(path) as zf:
        names = [n for n in zf.namelist() if n.startswith("xl/worksheets/sheet") and n.endswith(".xml")]
        for i, name in enumerate(sorted(names), 1):
            located.append((f"sheet {i}", _xml_text(zf.read(name))))
        if "xl/sharedStrings.xml" in zf.namelist():
            located.append(("shared strings", _xml_text(zf.read("xl/sharedStrings.xml"))))
        if "docProps/core.xml" in zf.namelist():
            located.append(("workbook metadata", _xml_text(zf.read("docProps/core.xml"))))
    return located


def _docx_part_roots(document) -> list:
    roots = [document.element]
    seen = {id(document.element)}
    for section in document.sections:
        for attr in (
            "header", "footer", "first_page_header", "first_page_footer",
            "even_page_header", "even_page_footer",
        ):
            part = getattr(section, attr, None)
            element = getattr(part, "_element", None) if part is not None else None
            if element is None or id(element) in seen:
                continue
            seen.add(id(element))
            roots.append(element)
    return roots


def _docx_paragraph_text(paragraph_el) -> str:
    return "".join((node.text or "") for node in paragraph_el.iter(W_T))


def _iter_docx_paragraphs(document):
    index = 0
    for root in _docx_part_roots(document):
        for paragraph in root.iter(W_P):
            index += 1
            yield index, paragraph


def _extract_docx(path: Path) -> list[tuple[str, str]]:
    docx = _load_optional("docx")
    located: list[tuple[str, str]] = []
    if docx is not None:
        document = docx.Document(str(path))
        located.extend(_office_core_texts(getattr(document, "core_properties", None), "document metadata"))
        for i, paragraph in _iter_docx_paragraphs(document):
            text = _docx_paragraph_text(paragraph)
            if text.strip():
                located.append((f"paragraph {i}", text))
        return located
    with zipfile.ZipFile(path) as zf:
        located.append(("document", _xml_text(zf.read("word/document.xml"))))
        for name in zf.namelist():
            if name.startswith("word/header") or name.startswith("word/footer"):
                located.append((name, _xml_text(zf.read(name))))
        if "docProps/core.xml" in zf.namelist():
            located.append(("document metadata", _xml_text(zf.read("docProps/core.xml"))))
    return located


def _extract_pptx(path: Path) -> list[tuple[str, str]]:
    pptx = _load_optional("pptx")
    located: list[tuple[str, str]] = []
    if pptx is not None:
        prs = pptx.Presentation(str(path))
        located.extend(_office_core_texts(getattr(prs, "core_properties", None), "presentation metadata"))
        for i, slide in enumerate(prs.slides, 1):
            bits: list[str] = []
            for shape in slide.shapes:
                bits.extend(_shape_texts(shape))
            notes = getattr(slide, "notes_slide", None) if slide.has_notes_slide else None
            if notes is not None:
                for shape in notes.shapes:
                    bits.extend(_shape_texts(shape))
            text = " ".join(bit for bit in bits if bit)
            if text:
                located.append((f"slide {i}", text))
        return located
    with zipfile.ZipFile(path) as zf:
        slides = sorted(n for n in zf.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n))
        for i, name in enumerate(slides, 1):
            located.append((f"slide {i}", _xml_text(zf.read(name))))
        notes = sorted(n for n in zf.namelist() if re.match(r"ppt/notesSlides/notesSlide\d+\.xml$", n))
        for i, name in enumerate(notes, 1):
            located.append((f"slide {i} notes", _xml_text(zf.read(name))))
        if "docProps/core.xml" in zf.namelist():
            located.append(("presentation metadata", _xml_text(zf.read("docProps/core.xml"))))
    return located


def _shape_texts(shape) -> list[str]:
    bits: list[str] = []
    if getattr(shape, "has_text_frame", False):
        text = shape.text_frame.text if shape.text_frame is not None else ""
        if text and text.strip():
            bits.append(text)
    if getattr(shape, "has_table", False):
        table = shape.table
        for row in table.rows:
            for cell in row.cells:
                if cell.text and cell.text.strip():
                    bits.append(cell.text)
    return bits


def _pdf_page_texts_pypdf(path: Path) -> tuple[list[str], bool]:
    from pypdf import PdfReader
    reader = PdfReader(str(path))
    if getattr(reader, "is_encrypted", False):
        try:
            reader.decrypt("")
        except Exception:
            return [], True
        if getattr(reader, "is_encrypted", False):
            return [], True
    return [(page.extract_text() or "") for page in reader.pages], False


def _ocr_page_text(path: Path, page_index: int) -> str:
    fitz = pymupdf_module()
    pytesseract = _load_optional("pytesseract")
    pil = _load_optional("PIL")
    if fitz is None or pytesseract is None or pil is None or not tesseract_available():
        return ""
    from PIL import Image
    doc = fitz.open(str(path))
    try:
        page = doc[page_index]
        pix = page.get_pixmap(dpi=200, alpha=False)
        image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
        return pytesseract.image_to_string(image) or ""
    finally:
        doc.close()


def _pdf_metadata_texts(path: Path) -> list[tuple[str, str]]:
    located: list[tuple[str, str]] = []
    fitz = pymupdf_module()
    meta = {}
    if fitz is not None:
        try:
            doc = fitz.open(str(path))
            try:
                meta = dict(doc.metadata or {})
            finally:
                doc.close()
        except Exception:
            meta = {}
    if not meta:
        try:
            from pypdf import PdfReader
            reader = PdfReader(str(path))
            info = getattr(reader, "metadata", None) or {}
            meta = {str(k).lstrip("/"): str(v) for k, v in dict(info).items() if v}
        except Exception:
            meta = {}
    for key, value in meta.items():
        if value and str(value).strip() and str(value).strip().lower() not in {"none", "null"}:
            located.append((f"pdf metadata {key}", str(value)))
    return located


def _extract_pdf(path: Path, ocr: bool = False) -> tuple[list[tuple[str, str]], str]:
    warning = ""
    try:
        pages, encrypted = _pdf_page_texts_pypdf(path)
    except Exception as exc:
        return [], f"Unreadable / Encrypted ({exc})"
    if encrypted:
        return [], "Unreadable / Encrypted"
    located: list[tuple[str, str]] = []
    scanned_pages = 0
    for i, text in enumerate(pages, 1):
        body = text or ""
        if not body.strip():
            scanned_pages += 1
            if ocr:
                body = _ocr_page_text(path, i - 1)
                if not body.strip() and not tesseract_available():
                    warning = TESSERACT_MISSING
        located.append((f"page {i}", body))
    located.extend(_pdf_metadata_texts(path))
    if scanned_pages and not ocr:
        warning = "Scanned / No Text pages need OCR for content audit."
    elif scanned_pages and ocr and not tesseract_available():
        warning = TESSERACT_MISSING
    return located, warning


def audit_file(path: Path, rel: str, detector: Detector, ocr: bool = False) -> dict:
    located, warning = extract_located_text(path, ocr=ocr)
    hits: list[dict] = []
    grouped: dict[tuple[str, str, str], int] = defaultdict(int)
    for location, text in located:
        for hit in detector.find_with_normalized(text):
            grouped[(location, hit["category"], hit["match"])] += 1
    for (location, category, match), count in grouped.items():
        hits.append({
            "rel": rel,
            "location": location,
            "category": category,
            "match": match,
            "count": count,
        })
    hits.sort(key=lambda item: (item["location"], item["category"], item["match"].casefold()))
    categories = sorted({item["category"] for item in hits})
    return {
        "rel": rel,
        "hits": hits,
        "hit_count": sum(item["count"] for item in hits),
        "categories": categories,
        "warning": warning,
        "flagged": bool(hits) or bool(warning and path.suffix.lower() in {".xls", ".pdf"}),
        "summary": _hit_summary(hits, warning),
    }


def _hit_summary(hits: list[dict], warning: str = "") -> str:
    if not hits and not warning:
        return "None"
    parts = []
    if hits:
        by_cat: dict[str, int] = defaultdict(int)
        for hit in hits:
            by_cat[hit["category"]] += hit["count"]
        parts.append(", ".join(f"{cat}: {n}" for cat, n in sorted(by_cat.items())))
        parts.append(f"{sum(by_cat.values())} hit(s)")
    if warning:
        parts.append(warning)
    return _plain(" | ".join(parts))


def write_audit_reports(out_dir: Path, file_audits: list[dict], notes: list[str] | None = None) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_path = out_dir / "redaction_audit.csv"
    txt_path = out_dir / "redaction_audit.txt"
    rows = []
    for item in file_audits:
        if item["hits"]:
            for hit in item["hits"]:
                rows.append(hit)
        elif item.get("warning") or item.get("quarantine"):
            rows.append({
                "rel": item["rel"],
                "location": "",
                "category": "review",
                "match": item.get("warning") or item.get("quarantine") or "",
                "count": 0,
            })
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=["rel", "location", "category", "match", "count"])
        writer.writeheader()
        for row in rows:
            writer.writerow({
                "rel": row.get("rel") or "",
                "location": row.get("location") or "",
                "category": row.get("category") or "",
                "match": _plain(str(row.get("match") or "")),
                "count": row.get("count") or 0,
            })
    flagged = [item for item in file_audits if item.get("flagged") or item.get("quarantine")]
    lines = [
        "Confidential Info and PII Audit",
        "=" * 40,
        f"Files scanned: {len(file_audits)}",
        f"Files flagged: {len(flagged)}",
        f"Total hits: {sum(item.get('hit_count') or 0 for item in file_audits)}",
        "",
        HUMAN_CHECK_NOTICE,
        "",
    ]
    for note in notes or []:
        lines.append(_plain(note))
    if notes:
        lines.append("")
    for item in file_audits:
        status = "FLAG" if item.get("flagged") or item.get("quarantine") else "CLEAR"
        lines.append(f"{status}: {item['rel']}")
        if item.get("summary") and item["summary"] != "None":
            lines.append(f"  {item['summary']}")
        if item.get("quarantine"):
            lines.append(f"  QUARANTINE: {item['quarantine']}")
        for hit in item.get("hits") or []:
            lines.append(
                f"  {hit['location']} [{hit['category']}] x{hit['count']}: {hit['match']}"
            )
    txt_path.write_text(_plain("\n".join(lines) + "\n"), encoding="utf-8")


def _copy_file(src: Path, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dest)


def build_clean_investor_folder(
    src: Path,
    files: list[Path],
    dest: Path,
    flagged_rels: set[str],
    quarantined: list[tuple[str, str]],
) -> None:
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True, exist_ok=True)
    omitted = []
    for path in files:
        rel = str(path.relative_to(src)).replace("\\", "/")
        if rel in flagged_rels:
            omitted.append(rel)
            continue
        _copy_file(path, dest / path.relative_to(src))
    lines = ["Quarantined files omitted from the clean investor folder", "=" * 40, ""]
    if omitted or quarantined:
        for rel in omitted:
            lines.append(rel)
        for rel, reason in quarantined:
            if rel not in omitted:
                lines.append(f"{rel} ({reason})")
    else:
        lines.append("None.")
    (dest / "quarantined_files.txt").write_text(_plain("\n".join(lines) + "\n"), encoding="utf-8")


def mask_boxes(image, boxes: list[tuple[int, int, int, int]], pad: int = 2):
    """Burn solid black boxes onto a Pillow image. Returns the same image."""
    from PIL import ImageDraw
    draw = ImageDraw.Draw(image)
    width, height = image.size
    for x0, y0, x1, y1 in boxes:
        left = max(0, int(x0) - pad)
        top = max(0, int(y0) - pad)
        right = min(width, int(x1) + pad)
        bottom = min(height, int(y1) + pad)
        if right > left and bottom > top:
            draw.rectangle([left, top, right, bottom], fill=(0, 0, 0))
    return image


def _ocr_words(image) -> list[dict]:
    pytesseract = _load_optional("pytesseract")
    if pytesseract is None:
        return []
    data = pytesseract.image_to_data(image, output_type=pytesseract.Output.DICT)
    words = []
    n = len(data.get("text") or [])
    for i in range(n):
        text = (data["text"][i] or "").strip()
        if not text:
            continue
        words.append({
            "text": text,
            "left": int(data["left"][i]),
            "top": int(data["top"][i]),
            "width": int(data["width"][i]),
            "height": int(data["height"][i]),
            "line": (int(data["block_num"][i]), int(data["par_num"][i]), int(data["line_num"][i])),
        })
    return words


def boxes_for_matches(words: list[dict], detector: Detector) -> list[tuple[int, int, int, int]]:
    """Map detector hits onto OCR word boxes, including multi-word terms."""
    if not words:
        return []
    boxes: list[tuple[int, int, int, int]] = []
    line_groups: dict[tuple, list[dict]] = defaultdict(list)
    for word in words:
        line_groups[word["line"]].append(word)
    full_text_parts = []
    spans: list[tuple[int, int, dict]] = []
    cursor = 0
    ordered = []
    for line in sorted(line_groups, key=lambda key: (line_groups[key][0]["top"], line_groups[key][0]["left"])):
        ordered.extend(sorted(line_groups[line], key=lambda item: item["left"]))
    for word in ordered:
        token = word["text"]
        start = cursor
        end = start + len(token)
        spans.append((start, end, word))
        full_text_parts.append(token)
        cursor = end + 1
    blob = " ".join(full_text_parts)
    for hit in detector.find(blob):
        covered = [word for start, end, word in spans if not (hit["end"] <= start or hit["start"] >= end)]
        if not covered:
            continue
        x0 = min(word["left"] for word in covered)
        y0 = min(word["top"] for word in covered)
        x1 = max(word["left"] + word["width"] for word in covered)
        y1 = max(word["top"] + word["height"] for word in covered)
        boxes.append((x0, y0, x1, y1))
    for i, word in enumerate(ordered[:-1]):
        nxt = ordered[i + 1]
        joined = (word["text"] + nxt["text"]).replace(" ", "")
        if word["text"].endswith("@") and detector.find(joined):
            group = [word, nxt]
            boxes.append((
                min(w["left"] for w in group),
                min(w["top"] for w in group),
                max(w["left"] + w["width"] for w in group),
                max(w["top"] + w["height"] for w in group),
            ))
    # Also catch custom terms that OCR split across neighbouring words.
    lowered = [word["text"].casefold() for word in ordered]
    for term in detector.custom_terms:
        parts = term.casefold().split()
        if not parts:
            continue
        width = len(parts)
        for i in range(0, len(lowered) - width + 1):
            window = lowered[i:i + width]
            if window == parts:
                group = ordered[i:i + width]
                boxes.append((
                    min(w["left"] for w in group),
                    min(w["top"] for w in group),
                    max(w["left"] + w["width"] for w in group),
                    max(w["top"] + w["height"] for w in group),
                ))
    return boxes


def _clear_pdf_metadata(doc) -> None:
    try:
        empty = {key: "" for key in (doc.metadata or {})}
        doc.set_metadata(empty)
    except Exception:
        pass
    try:
        doc.del_xml_metadata()
    except Exception:
        pass


def scrub_metadata(path: Path) -> None:
    """Strip identifying metadata from an investor-copy file. Never touches originals."""
    ext = path.suffix.lower()
    try:
        if ext == ".pdf":
            fitz = pymupdf_module()
            if fitz is None:
                return
            doc = fitz.open(str(path))
            try:
                _clear_pdf_metadata(doc)
                tmp = path.with_suffix(path.suffix + ".scrub")
                doc.save(str(tmp), garbage=4, deflate=True)
            finally:
                doc.close()
            tmp.replace(path)
            return
        if ext == ".docx":
            docx = _load_optional("docx")
            if docx is None:
                return
            document = docx.Document(str(path))
            _scrub_core_properties(getattr(document, "core_properties", None))
            document.save(str(path))
            return
        if ext == ".xlsx":
            openpyxl = _load_optional("openpyxl")
            if openpyxl is None:
                return
            wb = openpyxl.load_workbook(str(path))
            _scrub_core_properties(getattr(wb, "properties", None))
            wb.save(str(path))
            close = getattr(wb, "close", None)
            if close:
                close()
            return
        if ext == ".pptx":
            pptx = _load_optional("pptx")
            if pptx is None:
                return
            prs = pptx.Presentation(str(path))
            _scrub_core_properties(getattr(prs, "core_properties", None))
            prs.save(str(path))
    except Exception:
        return


def _page_has_text(page) -> bool:
    try:
        return bool((page.get_text("text") or "").strip())
    except Exception:
        return False


def _redact_text_page(page, needles: list[str]) -> int:
    applied = 0
    seen: set[tuple] = set()
    variants: list[str] = []
    for needle in needles:
        for item in (needle, needle.lower(), needle.upper(), needle.title()):
            if item and item not in variants:
                variants.append(item)
    for needle in variants:
        try:
            rects = page.search_for(needle)
        except Exception:
            rects = []
        for rect in rects:
            key = (round(rect.x0, 1), round(rect.y0, 1), round(rect.x1, 1), round(rect.y1, 1))
            if key in seen:
                continue
            seen.add(key)
            page.add_redact_annot(rect, fill=(0, 0, 0))
            applied += 1
    if applied:
        page.apply_redactions(images=0)
    return applied


def redact_pdf(src: Path, dest: Path, detector: Detector, ocr: bool = False) -> tuple[bool, str]:
    """True redaction for text PDFs, optional OCR flatten for scanned pages."""
    fitz = pymupdf_module()
    if fitz is None:
        return False, PYMUPDF_MISSING
    try:
        doc = fitz.open(str(src))
    except Exception as exc:
        return False, f"Unreadable / Encrypted ({exc})"
    if getattr(doc, "is_encrypted", False) or getattr(doc, "needs_pass", False):
        doc.close()
        return False, "Unreadable / Encrypted"
    out = fitz.open()
    try:
        for page in doc:
            has_text = _page_has_text(page)
            page_text = page.get_text("text") or ""
            needles = detector.match_strings(page_text)
            needles.extend(wrapped_email_fragments(page_text))
            if has_text:
                _redact_text_page(page, needles)
                out.insert_pdf(doc, from_page=page.number, to_page=page.number)
                continue
            if not ocr:
                return False, "Scanned / No Text page requires OCR redaction or manual review."
            if not tesseract_available() or not pillow_available():
                return False, TESSERACT_MISSING
            from PIL import Image
            pix = page.get_pixmap(dpi=200, alpha=False)
            image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            ocr_text = ""
            pytesseract = _load_optional("pytesseract")
            if pytesseract is not None:
                ocr_text = pytesseract.image_to_string(image) or ""
            words = _ocr_words(image)
            local = Detector(detector.categories, detector.custom_terms)
            # Include matches found in OCR text even if word grouping differs.
            boxes = boxes_for_matches(words, local)
            if local.find_with_normalized(ocr_text) or boxes:
                mask_boxes(image, boxes)
            buf = io.BytesIO()
            image.save(buf, format="PNG")
            new_page = out.new_page(width=page.rect.width, height=page.rect.height)
            new_page.insert_image(new_page.rect, stream=buf.getvalue())
        dest.parent.mkdir(parents=True, exist_ok=True)
        _clear_pdf_metadata(out)
        out.save(str(dest), garbage=4, deflate=True)
        return True, ""
    except Exception as exc:
        return False, f"PDF redaction failed ({exc})"
    finally:
        out.close()
        doc.close()


def _set_paragraph_text(paragraph, text: str) -> None:
    if paragraph.text == text:
        return
    if paragraph.runs:
        paragraph.runs[0].text = text
        for run in paragraph.runs[1:]:
            run.text = ""
    else:
        paragraph.add_run(text)


def _redact_docx_paragraph_el(paragraph_el, detector: Detector) -> None:
    nodes = list(paragraph_el.iter(W_T))
    if not nodes:
        return
    full = "".join(node.text or "" for node in nodes)
    redacted = detector.redact_text(full)
    if redacted == full:
        return
    nodes[0].text = redacted
    for node in nodes[1:]:
        node.text = ""


def _scrub_core_properties(props) -> None:
    if props is None:
        return
    for field in (
        "author", "creator", "last_modified_by", "lastModifiedBy", "comments",
        "title", "subject", "keywords", "category", "identifier",
        "content_status", "contentStatus", "description",
    ):
        if hasattr(props, field):
            try:
                setattr(props, field, "")
            except Exception:
                pass


def redact_docx(src: Path, dest: Path, detector: Detector) -> tuple[bool, str]:
    docx = _load_optional("docx")
    if docx is None:
        return False, OFFICE_MISSING[".docx"]
    try:
        document = docx.Document(str(src))
        for _index, paragraph in _iter_docx_paragraphs(document):
            _redact_docx_paragraph_el(paragraph, detector)
        _scrub_core_properties(getattr(document, "core_properties", None))
        dest.parent.mkdir(parents=True, exist_ok=True)
        document.save(str(dest))
        return True, ""
    except Exception as exc:
        return False, f"Unreadable / Encrypted ({exc})"


def _adjacent_label_requires_redaction(label: str, value: str, detector: Detector) -> bool:
    """True when a label cell pairs with an adjacent value cell on the same row."""
    if not label or not value or not ROW_LABEL_RE.search(label):
        return False
    if detector.find_with_normalized(value):
        return True
    joined = f"{label} {value}"
    hits = detector.find_with_normalized(joined)
    if not hits:
        digits = _digits(value)
        label_l = label.casefold()
        if "tfn" in label_l or "tax file" in label_l:
            return "tfn" in detector.categories and len(digits) in (8, 9)
        if "abn" in label_l:
            return "abn" in detector.categories and len(digits) == 11
        if "bsb" in label_l:
            return "bank" in detector.categories and len(digits) == 6
        if "account" in label_l or "acct" in label_l or label_l.strip() in {"a/c", "ac"}:
            return "bank" in detector.categories and 5 <= len(digits) <= 10
        return False
    value_digits = _digits(value)
    for hit in hits:
        match = hit.get("match") or ""
        if value in match or (value_digits and value_digits in _digits(match)):
            return True
    return False


def redact_xlsx(src: Path, dest: Path, detector: Detector) -> tuple[bool, str]:
    openpyxl = _load_optional("openpyxl")
    if openpyxl is None:
        return False, OFFICE_MISSING[".xlsx"]
    try:
        wb = openpyxl.load_workbook(str(src))
        _scrub_core_properties(getattr(wb, "properties", None))
        defined = getattr(wb, "defined_names", None)
        if defined is not None:
            try:
                names = list(defined)
            except Exception:
                names = []
            for name in names:
                defn = defined[name]
                attr = str(getattr(defn, "attr_text", "") or "")
                blob = f"{name} {attr}"
                if detector.find_with_normalized(blob):
                    try:
                        del defined[name]
                    except Exception:
                        try:
                            defn.attr_text = detector.redact_text(attr) or "Sheet1!$A$1"
                        except Exception:
                            pass
        for ws in wb.worksheets:
            for attr in ("oddHeader", "oddFooter", "evenHeader", "evenFooter", "firstHeader", "firstFooter"):
                header = getattr(ws, attr, None)
                if header is None:
                    continue
                for side in ("left", "center", "right"):
                    part = getattr(header, side, None)
                    if part is not None and getattr(part, "text", None):
                        part.text = detector.redact_text(str(part.text))
            for row in ws.iter_rows():
                row_bits = [_xlsx_cell_text(cell.value) for cell in row]
                row_text = " ".join(bit for bit in row_bits if bit)
                row_labelled_tfn = bool(TFN_LABEL_RE.search(row_text))
                cells = list(row)
                for index, cell in enumerate(cells):
                    value = cell.value
                    text = _xlsx_cell_text(value)
                    left = _xlsx_cell_text(cells[index - 1].value) if index else ""
                    right = _xlsx_cell_text(cells[index + 1].value) if index + 1 < len(cells) else ""
                    adjacent_hit = _adjacent_label_requires_redaction(left, text, detector) or (
                        _adjacent_label_requires_redaction(right, text, detector)
                    )
                    if isinstance(value, str):
                        cell.value = REDACTED if adjacent_hit else detector.redact_text(value)
                    elif isinstance(value, (int, float)) and not isinstance(value, bool):
                        hits = detector.find_with_normalized(text)
                        digits = _digits(text)
                        labelled_numeric_tfn = (
                            row_labelled_tfn and "tfn" in detector.categories and len(digits) in (8, 9)
                        )
                        if hits or labelled_numeric_tfn or adjacent_hit:
                            cell.value = REDACTED
                    comment = getattr(cell, "comment", None)
                    if comment is not None and getattr(comment, "text", None):
                        comment.text = detector.redact_text(str(comment.text))
        dest.parent.mkdir(parents=True, exist_ok=True)
        wb.save(str(dest))
        close = getattr(wb, "close", None)
        if close:
            close()
        return True, ""
    except Exception as exc:
        return False, f"Unreadable / Encrypted ({exc})"


def _redact_shape(shape, detector: Detector) -> None:
    if getattr(shape, "has_text_frame", False) and shape.text_frame is not None:
        for para in shape.text_frame.paragraphs:
            full = "".join(run.text or "" for run in para.runs) or (para.text or "")
            redacted = detector.redact_text(full)
            if redacted == full:
                continue
            if para.runs:
                para.runs[0].text = redacted
                for run in para.runs[1:]:
                    run.text = ""
            else:
                para.text = redacted
    if getattr(shape, "has_table", False):
        for row in shape.table.rows:
            for cell in row.cells:
                for para in cell.text_frame.paragraphs:
                    full = "".join(run.text or "" for run in para.runs) or (para.text or "")
                    redacted = detector.redact_text(full)
                    if redacted == full:
                        continue
                    if para.runs:
                        para.runs[0].text = redacted
                        for run in para.runs[1:]:
                            run.text = ""
                    else:
                        para.text = redacted


def redact_pptx(src: Path, dest: Path, detector: Detector) -> tuple[bool, str]:
    pptx = _load_optional("pptx")
    if pptx is None:
        return False, OFFICE_MISSING[".pptx"]
    try:
        prs = pptx.Presentation(str(src))
        for slide in prs.slides:
            for shape in slide.shapes:
                _redact_shape(shape, detector)
            if slide.has_notes_slide:
                for shape in slide.notes_slide.shapes:
                    _redact_shape(shape, detector)
        _scrub_core_properties(getattr(prs, "core_properties", None))
        dest.parent.mkdir(parents=True, exist_ok=True)
        prs.save(str(dest))
        return True, ""
    except Exception as exc:
        return False, f"Unreadable / Encrypted ({exc})"


def redact_csv(src: Path, dest: Path, detector: Detector) -> tuple[bool, str]:
    try:
        with src.open(newline="", encoding="utf-8", errors="replace") as fh:
            rows = list(csv.reader(fh))
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh)
            for row in rows:
                row_text = ", ".join(row)
                labelled_tfn = bool(TFN_LABEL_RE.search(row_text))
                out_row = []
                for index, cell in enumerate(row):
                    redacted = detector.redact_text(cell)
                    digits = _digits(cell)
                    left = row[index - 1] if index else ""
                    right = row[index + 1] if index + 1 < len(row) else ""
                    adjacent_hit = _adjacent_label_requires_redaction(left, cell, detector) or (
                        _adjacent_label_requires_redaction(right, cell, detector)
                    )
                    if adjacent_hit or (
                        labelled_tfn
                        and "tfn" in detector.categories
                        and redacted == cell
                        and len(digits) in (8, 9)
                        and digits == cell.strip()
                    ):
                        redacted = REDACTED
                    out_row.append(redacted)
                writer.writerow(out_row)
        return True, ""
    except Exception as exc:
        return False, f"Unreadable / Encrypted ({exc})"


def redact_file(src: Path, dest: Path, detector: Detector, ocr: bool = False) -> tuple[bool, str]:
    ext = src.suffix.lower()
    if ext == ".csv":
        return redact_csv(src, dest, detector)
    if ext == ".docx":
        return redact_docx(src, dest, detector)
    if ext == ".xlsx":
        return redact_xlsx(src, dest, detector)
    if ext == ".pptx":
        return redact_pptx(src, dest, detector)
    if ext == ".pdf":
        return redact_pdf(src, dest, detector, ocr=ocr)
    if ext == ".xls":
        return False, "Legacy .xls requires manual review."
    return False, "Unsupported file type."


def file_needs_review(path: Path, count_label: str = "") -> str:
    ext = path.suffix.lower()
    if ext == ".xls":
        return "Legacy .xls requires manual review."
    label = count_label or ""
    if "Unreadable" in label or "Encrypted" in label:
        return "Unreadable / Encrypted file requires manual review."
    return ""


def build_redacted_investor_copy(
    src: Path,
    files: list[Path],
    dest: Path,
    detector: Detector,
    audits: dict[str, dict],
    ocr: bool = False,
    count_by_rel: dict[str, str] | None = None,
) -> list[dict]:
    """Write investor_redacted tree. Never modifies source files."""
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True, exist_ok=True)
    count_by_rel = count_by_rel or {}
    results = []
    notes: list[str] = []
    if pymupdf_module() is None:
        notes.append(PYMUPDF_MISSING)
    if ocr and not tesseract_available():
        notes.append(TESSERACT_MISSING)
    for path in files:
        rel = str(path.relative_to(src)).replace("\\", "/")
        audit = audits.get(rel) or {"hits": [], "hit_count": 0, "warning": ""}
        review = file_needs_review(path, count_by_rel.get(rel, ""))
        target = dest / path.relative_to(src)
        record = {
            "rel": rel,
            "copied": False,
            "redacted": False,
            "quarantine": "",
        }
        if review:
            record["quarantine"] = review
            results.append(record)
            continue
        if path.suffix.lower() == ".pdf" and pymupdf_module() is None:
            record["quarantine"] = PYMUPDF_MISSING
            results.append(record)
            continue
        if audit.get("hit_count"):
            ok, reason = redact_file(path, target, detector, ocr=ocr)
            if ok:
                scrub_metadata(target)
                record["redacted"] = True
            else:
                record["quarantine"] = reason or "Redaction failed. Manual review required."
                if target.exists():
                    target.unlink()
            results.append(record)
            continue
        # No hits: still refuse to copy scanned PDFs that could not be inspected.
        warning = audit.get("warning") or ""
        if path.suffix.lower() == ".pdf" and "Scanned" in (count_by_rel.get(rel, "") + " " + warning):
            if not ocr:
                record["quarantine"] = "Scanned / No Text PDF requires OCR or manual review."
                results.append(record)
                continue
            if not tesseract_available() or pymupdf_module() is None:
                record["quarantine"] = TESSERACT_MISSING if not tesseract_available() else PYMUPDF_MISSING
                results.append(record)
                continue
            ok, reason = redact_pdf(path, target, detector, ocr=True)
            if ok:
                scrub_metadata(target)
                record["redacted"] = True
            else:
                record["quarantine"] = reason
            results.append(record)
            continue
        if warning.startswith("Unreadable"):
            record["quarantine"] = warning
            results.append(record)
            continue
        _copy_file(path, target)
        scrub_metadata(target)
        record["copied"] = True
        results.append(record)
    listing = ["Investor redacted copy", "=" * 40, HUMAN_CHECK_NOTICE, ""]
    listing.extend(notes)
    if notes:
        listing.append("")
    quarantined = [item for item in results if item["quarantine"]]
    listing.append(f"Redacted files: {sum(1 for item in results if item['redacted'])}")
    listing.append(f"Copied clean files: {sum(1 for item in results if item['copied'])}")
    listing.append(f"Quarantined files: {len(quarantined)}")
    listing.append("")
    if quarantined:
        listing.append("Manual review required:")
        for item in quarantined:
            listing.append(f"  {item['rel']}: {item['quarantine']}")
    else:
        listing.append("Manual review required: None.")
    (dest / "investor_redacted_manifest.txt").write_text(
        _plain("\n".join(listing) + "\n"), encoding="utf-8"
    )
    return results


def _resolve_investor_out(investor_out: str | Path | None, out_dir: Path, default_name: str) -> Path:
    """Resolve an explicit investor folder from CWD. Defaults stay inside --out."""
    if not investor_out:
        return Path(out_dir) / default_name
    path = Path(investor_out)
    if path.is_absolute():
        return path
    return Path.cwd() / path


def run_redaction_pass(
    src: Path,
    out_dir: Path,
    files: list[Path],
    *,
    mode: str = "flag",
    ocr: bool = False,
    categories: list[str] | None = None,
    custom_terms: str | list[str] | None = None,
    investor_out: str | Path | None = None,
    count_by_rel: dict[str, str] | None = None,
) -> dict:
    """Detect PII, write audit reports, and optionally build an investor folder."""
    detector = Detector(categories, custom_terms)
    mode = (mode or "flag").strip().lower()
    if mode not in {"flag", "redact"}:
        mode = "flag"
    file_audits: list[dict] = []
    by_rel: dict[str, dict] = {}
    notes: list[str] = []
    if ocr and not tesseract_available():
        notes.append(TESSERACT_MISSING)
    if mode == "redact" and pymupdf_module() is None:
        notes.append(PYMUPDF_MISSING)
    count_by_rel = count_by_rel or {}
    for path in files:
        rel = str(path.relative_to(src)).replace("\\", "/")
        audit = audit_file(path, rel, detector, ocr=ocr)
        review = file_needs_review(path, count_by_rel.get(rel, ""))
        if review:
            audit["quarantine"] = review
            audit["flagged"] = True
            if not audit["summary"] or audit["summary"] == "None":
                audit["summary"] = review
        elif audit.get("warning") and path.suffix.lower() == ".pdf" and "Scanned" in (
            count_by_rel.get(rel, "") + " " + (audit.get("warning") or "")
        ):
            audit["flagged"] = True
        file_audits.append(audit)
        by_rel[rel] = audit

    investor_path = None
    redaction_results: list[dict] = []
    if mode == "redact":
        investor_path = _resolve_investor_out(investor_out, out_dir, "investor_redacted")
        redaction_results = build_redacted_investor_copy(
            src, files, investor_path, detector, by_rel, ocr=ocr, count_by_rel=count_by_rel,
        )
        for item in redaction_results:
            audit = by_rel.get(item["rel"])
            if audit is not None and item.get("quarantine"):
                audit["quarantine"] = item["quarantine"]
                audit["flagged"] = True
    elif investor_out:
        investor_path = _resolve_investor_out(investor_out, out_dir, "investor_clean")
        flagged = {item["rel"] for item in file_audits if item.get("flagged")}
        quarantined = [
            (item["rel"], item.get("quarantine") or item.get("warning") or "flagged")
            for item in file_audits if item.get("flagged")
        ]
        build_clean_investor_folder(src, files, investor_path, flagged, quarantined)

    write_audit_reports(out_dir, file_audits, notes=notes)
    return {
        "mode": mode,
        "ocr": ocr,
        "categories": detector.categories,
        "custom_terms": detector.custom_terms,
        "files": file_audits,
        "by_rel": by_rel,
        "hit_count": sum(item.get("hit_count") or 0 for item in file_audits),
        "flagged_count": sum(1 for item in file_audits if item.get("flagged")),
        "investor_out": str(investor_path) if investor_path else "",
        "notes": notes,
        "results": redaction_results,
        "audit_csv": str(out_dir / "redaction_audit.csv"),
        "audit_txt": str(out_dir / "redaction_audit.txt"),
    }
