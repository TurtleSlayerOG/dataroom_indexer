"""Offline VDR folder renumbering and filename normalization. Never modifies originals."""
from __future__ import annotations

import csv
import re
import shutil
from pathlib import Path

import watermark as stamp

MAX_FILENAME = 100
UNCATEGORIZED_ID = "99"
UNCATEGORIZED_NAME = "Uncategorized"
ILLEGAL_RE = re.compile(r'[<>:"/\\|?*#%&{}~+]')
COPY_PREFIX_RE = re.compile(r"(?i)^(?:copy[\s_\-]+of[\s_\-]+)+")
NUMBER_SUFFIX_RE = re.compile(r"(?i)[\s_\-]*\((\d+)\)$")
COPY_SUFFIX_RE = re.compile(
    r"(?i)(?:[\s_\-]+copy(?:[\s_\-]*\((\d+)\))?|[\s_\-]*-[\s_\-]*copy)$"
)
FINAL_COPY_RE = re.compile(r"(?i)(?:[\s_\-]+final[\s_\-]*copy|[\s_\-]*final[\s_\-]*copy[\s_\-]*)$")
FINAL_VERSION_RE = re.compile(r"(?i)(?:[\s_\-]*final[\s_\-]*v\d+[\s_\-]*final)+")
MULTI_SEP_RE = re.compile(r"[\s_\-]+")


def _plain(text: str) -> str:
    if not text:
        return ""
    return (
        text.replace("\u2014", "-")
        .replace("\u2013", "-")
        .replace("\u2011", "-")
        .replace("\u2212", "-")
    )


def section_folder_name(section_id: str, section_name: str) -> str:
    raw = section_name or ""
    raw = re.sub(r"^\d+\s+", "", raw).strip()
    slug = re.sub(r"[^A-Za-z0-9]+", "_", raw).strip("_")
    slug = slug or "Section"
    ident = (section_id or UNCATEGORIZED_ID).zfill(2)
    return f"{ident}_{slug}"


def _strip_clutter(stem: str) -> tuple[str, list[str]]:
    notes: list[str] = []
    text = stem or ""
    original = text
    text = COPY_PREFIX_RE.sub("", text)
    if text != original:
        notes.append("stripped Copy of prefix")
        original = text
    changed = True
    while changed:
        changed = False
        updated = NUMBER_SUFFIX_RE.sub("", text)
        if updated != text:
            notes.append("stripped copy suffix")
            text = updated
            changed = True
        updated = FINAL_COPY_RE.sub("", text)
        if updated != text:
            notes.append("stripped Final Copy clutter")
            text = updated
            changed = True
        updated = FINAL_VERSION_RE.sub("", text)
        if updated != text:
            notes.append("stripped FINAL version clutter")
            text = updated
            changed = True
        updated = COPY_SUFFIX_RE.sub("", text)
        if updated != text:
            notes.append("stripped copy suffix")
            text = updated
            changed = True
    return text.strip(" ._-\t"), notes


def normalize_filename(name: str, prefix: str = "") -> tuple[str, list[str]]:
    """Return a safe VDR filename and notes. prefix looks like '01.01_'."""
    notes: list[str] = []
    path = Path(name)
    ext = path.suffix.lower()
    stem = path.stem
    if ILLEGAL_RE.search(stem) or ILLEGAL_RE.search(ext):
        notes.append("replaced illegal characters")
    stem, clutter_notes = _strip_clutter(stem)
    notes.extend(clutter_notes)
    stem = ILLEGAL_RE.sub("_", stem)
    stem = MULTI_SEP_RE.sub("_", stem).strip("._")
    if not stem:
        stem = "Document"
        notes.append("empty name fallback Document")
    ext = ILLEGAL_RE.sub("", ext) or path.suffix.lower()
    budget = MAX_FILENAME - len(prefix) - len(ext)
    if budget < 1:
        budget = 1
    if len(stem) > budget:
        stem = stem[:budget].rstrip("._")
        notes.append("truncated to max filename length")
        if not stem:
            stem = "Document"[:budget]
    filename = f"{prefix}{stem}{ext}"
    if len(filename) > MAX_FILENAME:
        keep = MAX_FILENAME - len(ext)
        filename = filename[:keep].rstrip("._") + ext
        notes.append("truncated to max filename length")
    return filename, notes


def unique_filename(folder: Path, filename: str) -> str:
    candidate = filename
    stem = Path(filename).stem
    ext = Path(filename).suffix
    index = 2
    while (folder / candidate).exists():
        suffix = f"_{index}"
        budget = MAX_FILENAME - len(ext) - len(suffix)
        trimmed = stem[: max(1, budget)].rstrip("._")
        candidate = f"{trimmed}{suffix}{ext}"
        index += 1
    return candidate


def resolve_vdr_out(vdr_out: str | Path | None, out_dir: Path) -> Path:
    if not vdr_out:
        return Path(out_dir) / "investor_vdr"
    path = Path(vdr_out)
    if path.is_absolute():
        return path
    return Path.cwd() / path


def _section_lookup(taxonomy: dict) -> list[dict]:
    sections = []
    for item in taxonomy.get("sections") or []:
        ident = str(item.get("id") or "").zfill(2)
        name = item.get("name") or ident
        sections.append({
            "id": ident,
            "name": name,
            "folder": section_folder_name(ident, name),
        })
    return sections


def standalone_quarantine_reason(row: dict) -> str:
    """Keep legacy .xls and unreadable PDFs out of a standalone VDR tree."""
    rel = str(row.get("rel") or "")
    ext = Path(rel).suffix.lower()
    count = str(row.get("count") or "")
    ftype = str(row.get("ftype") or "").upper()
    if ext == ".xls" or ftype == "XLS":
        return "Legacy .xls requires manual review."
    if (ext == ".pdf" or ftype == "PDF") and ("Unreadable" in count or "Encrypted" in count):
        return "Unreadable / Encrypted file requires manual review."
    return ""


def _primary_section(row: dict, sections: list[dict]) -> dict:
    primary = (row.get("dd_primary") or "").strip()
    for item in sections:
        if primary and (primary == item["name"] or primary.endswith(item["name"]) or item["name"] in primary):
            return item
        if primary and item["id"] and primary.startswith(item["id"]):
            return item
    return {
        "id": UNCATEGORIZED_ID,
        "name": UNCATEGORIZED_NAME,
        "folder": f"{UNCATEGORIZED_ID}_{UNCATEGORIZED_NAME}",
    }


def build_vdr_export(
    *,
    src: Path,
    rows: list[dict],
    taxonomy: dict,
    dest: Path,
    source_root: Path,
    stamp_by_rel: dict[str, dict] | None = None,
    redaction_by_rel: dict[str, dict] | None = None,
    skip_rels: set[str] | None = None,
) -> dict:
    """Copy investor-ready files into a numbered VDR tree. Never writes to src."""
    stamp_by_rel = stamp_by_rel or {}
    redaction_by_rel = redaction_by_rel or {}
    skip_rels = set(skip_rels or [])
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True, exist_ok=True)
    sections = _section_lookup(taxonomy)
    grouped: dict[str, list[dict]] = {}
    mapping: list[dict] = []
    for row in rows:
        rel = row["rel"]
        redaction = redaction_by_rel.get(rel) or {}
        stamp_info = stamp_by_rel.get(rel) or {}
        quarantine = (
            redaction.get("quarantine")
            or (stamp_info.get("status") == stamp.QUARANTINED and (stamp_info.get("note") or "Quarantined"))
            or standalone_quarantine_reason(row)
            or ""
        )
        if rel in skip_rels or quarantine:
            mapping.append({
                "Original Path": rel,
                "Normalized VDR Path": "",
                "DD Section": row.get("dd_primary") or UNCATEGORIZED_NAME,
                "Bates Range": stamp_info.get("bates_range") or "",
                "Redaction Status": "QUARANTINED" if quarantine else (redaction.get("status") or ""),
                "SHA-256 (Output)": "",
                "Notes": quarantine or "Omitted from clean VDR tree",
            })
            continue
        section = _primary_section(row, sections)
        grouped.setdefault(section["folder"], []).append({
            "row": row,
            "section": section,
            "stamp": stamp_info,
            "redaction": redaction,
        })

    for folder_name, items in grouped.items():
        items.sort(key=lambda item: item["row"]["rel"].lower())
        folder = dest / folder_name
        folder.mkdir(parents=True, exist_ok=True)
        for index, item in enumerate(items, 1):
            row = item["row"]
            rel = row["rel"]
            section = item["section"]
            prefix = f"{section['id']}.{index:02d}_"
            source_name = Path(rel).name
            filename, notes = normalize_filename(source_name, prefix=prefix)
            filename = unique_filename(folder, filename)
            source_path = source_root / rel
            if not source_path.is_file():
                mapping.append({
                    "Original Path": rel,
                    "Normalized VDR Path": "",
                    "DD Section": section["name"],
                    "Bates Range": (item["stamp"] or {}).get("bates_range") or "",
                    "Redaction Status": (item["redaction"] or {}).get("status") or "",
                    "SHA-256 (Output)": "",
                    "Notes": "Investor copy missing; omitted from clean VDR tree",
                })
                continue
            target = folder / filename
            shutil.copy2(source_path, target)
            digest = stamp.sha256_file(target)
            redaction = item["redaction"] or {}
            if redaction.get("redacted"):
                redaction_status = "REDACTED"
            elif redaction.get("copied"):
                redaction_status = "COPIED"
            elif redaction:
                redaction_status = redaction.get("status") or ""
            else:
                redaction_status = ""
            mapping.append({
                "Original Path": rel,
                "Normalized VDR Path": f"{folder_name}/{filename}",
                "DD Section": section["name"],
                "Bates Range": (item["stamp"] or {}).get("bates_range") or "",
                "Redaction Status": redaction_status,
                "SHA-256 (Output)": digest,
                "Notes": "; ".join(notes),
            })
            row["vdr_path"] = f"{folder_name}/{filename}"
            row["vdr_section"] = section["name"]
    mapping.sort(key=lambda item: (item["Original Path"] or "").lower())
    return {
        "dest": str(dest),
        "mapping": mapping,
        "normalized_count": sum(1 for item in mapping if item.get("Normalized VDR Path")),
        "omitted_count": sum(1 for item in mapping if not item.get("Normalized VDR Path")),
    }


MAP_FIELDS = [
    "Original Path",
    "Normalized VDR Path",
    "DD Section",
    "Bates Range",
    "Redaction Status",
    "SHA-256 (Output)",
    "Notes",
]


def write_vdr_mapping(out_dir: Path, vdr_dir: Path, result: dict) -> None:
    rows = result.get("mapping") or []
    csv_path = out_dir / "vdr_path_mapping.csv"
    txt_path = out_dir / "vdr_path_mapping.txt"
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=MAP_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    lines = [
        "VDR path mapping",
        "=" * 40,
        f"Normalized files: {result.get('normalized_count') or 0}",
        f"Omitted files: {result.get('omitted_count') or 0}",
        "",
    ]
    for item in rows:
        dest = item.get("Normalized VDR Path") or "(omitted)"
        lines.append(f"{item.get('Original Path')} -> {dest}")
        extra = []
        if item.get("DD Section"):
            extra.append(item["DD Section"])
        if item.get("Bates Range"):
            extra.append(item["Bates Range"])
        if item.get("Redaction Status"):
            extra.append(item["Redaction Status"])
        if item.get("Notes"):
            extra.append(item["Notes"])
        if extra:
            lines.append("  " + " | ".join(extra))
    txt_path.write_text(_plain("\n".join(lines) + "\n"), encoding="utf-8")
    if vdr_dir.is_dir():
        shutil.copy2(csv_path, vdr_dir / "vdr_path_mapping.csv")
        shutil.copy2(txt_path, vdr_dir / "vdr_path_mapping.txt")
