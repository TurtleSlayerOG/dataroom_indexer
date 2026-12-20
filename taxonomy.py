"""Institutional due-diligence taxonomies. Offline, no network."""
from __future__ import annotations

import json
import re
from pathlib import Path

from sector_presets import SECTOR_PRESET_ORDER, SECTOR_PRESETS

DEFAULT_PRESET = "mining"
MAX_SECTIONS = 40
MAX_KEYWORDS = 80
CORE_PRESET_ORDER = ("mining", "general", "basic")
PRESET_ORDER = CORE_PRESET_ORDER + tuple(SECTOR_PRESET_ORDER)


class TaxonomyError(ValueError):
    """A preset name or custom taxonomy JSON is not usable."""


def _section(section_id: str, name: str, keywords: list[str]) -> dict:
    return {"id": section_id, "name": name, "keywords": list(keywords)}


BASIC_SECTIONS = [
    _section("01", "Corporate", [
        "corporate", "constitution", "cap table", "register", "governance", "board", "asic", "org",
    ]),
    _section("02", "Financial", [
        "financial", "model", "budget", "accounts", "audit", "tax", "cashflow", "p&l", "balance",
    ]),
    _section("03", "Legal", [
        "legal", "contract", "agreement", "lease", "licence", "license", "tenure", "permit", "ip", "litigation",
    ]),
    _section("04", "Technical", [
        "technical", "geology", "resource", "reserve", "assay", "engineering", "feasibility", "study", "report",
    ]),
    _section("05", "ESG", [
        "esg", "environment", "safety", "sustainability", "community", "native title", "heritage", "rehabilitation",
    ]),
]

_MINING_CORE = [
    _section("01", "01 Corporate & Governance", [
        "corporate", "governance", "constitution", "asic", "asic extract", "cap table",
        "shareholder register", "shareholder", "board", "committee", "minutes",
        "org", "organisation", "organization",
    ]),
    _section("02", "02 Financial & Accounting", [
        "financial", "accounting", "audited", "audited financials", "management accounts",
        "accounts", "financial model", "model", "budget", "budgets", "working capital",
        "cashflow", "cash flow", "p&l", "profit and loss", "balance sheet", "balance",
    ]),
    _section("03", "03 Tax", [
        "tax", "tax return", "tax returns", "ato", "stamp duty", "gst", "franking",
        "r&d", "research and development", "tax loss", "tax losses", "transfer pricing",
    ]),
    _section("04", "04 Legal & Litigation", [
        "legal", "litigation", "material contract", "contract", "contracts",
        "agreement", "agreements", "nda", "ndas", "dispute", "disputes",
        "claim", "claims", "guarantee", "guarantees", "regulatory notice",
    ]),
    _section("05", "05 Tenure, Permits & Royalties", [
        "tenure", "ml", "epm", "mining lease", "mining leases", "tenement",
        "tenement schedule", "permit", "permits", "licence", "license", "licences",
        "licenses", "land access", "royalty", "royalties",
    ]),
    _section("06", "06 Technical & Geology", [
        "technical", "geology", "jorc", "ni 43-101", "resource", "reserve", "drilling",
        "assay", "assays", "metallurgy", "engineering", "pfs", "dfs", "feasibility", "study",
    ]),
    _section("07", "07 Commercial & Offtake", [
        "commercial", "offtake", "sales", "marketing", "customer", "customers",
        "logistics", "supplier", "suppliers", "supply chain",
    ]),
    _section("08", "08 ESG, Environment & Safety", [
        "esg", "environment", "environmental", "environmental approval", "eis",
        "rehabilitation", "bond", "bonds", "native title", "cultural heritage", "heritage",
        "community", "whs", "hse", "safety", "sustainability",
    ]),
    _section("09", "09 People, HR & Remuneration", [
        "people", "hr", "human resources", "employment", "executive contract", "org chart",
        "esop", "option", "options", "contractor", "contractors", "superannuation", "remuneration",
    ]),
    _section("10", "10 IP & Technology", [
        "ip", "intellectual property", "patent", "patents", "trademark", "trademarks",
        "trade secret", "trade secrets", "software licence", "software license",
        "information technology", "it systems", "data", "cyber", "cybersecurity", "technology",
    ]),
    _section("11", "11 Property, Plant & Equipment", [
        "property", "plant", "equipment", "freehold", "property lease", "property leases",
        "fixed asset", "fixed assets", "asset register", "equipment lease", "equipment leases",
        "valuation", "valuations",
    ]),
    _section("12", "12 Financing, Debt & Security", [
        "financing", "finance", "debt", "debt facility", "debt facilities", "loan", "loans",
        "convertible note", "convertible notes", "ppsr", "security deed", "security deeds",
        "covenant", "covenants",
    ]),
    _section("13", "13 Insurance & Risk", [
        "insurance", "insurance policy", "policy schedule", "d&o", "directors and officers",
        "claims history", "risk register", "risk registers", "risk",
    ]),
]

_GENERAL_05 = _section("05", "05 Regulatory, Permits & Licences", [
    "regulatory", "regulation", "regulations", "permit", "permits", "licence", "license",
    "licences", "licenses", "licensing", "approval", "approvals", "compliance",
])
_GENERAL_06 = _section("06", "06 Operations & Technical", [
    "operations", "operational", "technical", "engineering", "production", "maintenance", "process",
])


def _clone_sections(sections: list[dict]) -> list[dict]:
    return [_section(item["id"], item["name"], item["keywords"]) for item in sections]


def _mining_sections() -> list[dict]:
    return _clone_sections(_MINING_CORE)


def _general_sections() -> list[dict]:
    sections = _mining_sections()
    sections[4] = _section(_GENERAL_05["id"], _GENERAL_05["name"], _GENERAL_05["keywords"])
    sections[5] = _section(_GENERAL_06["id"], _GENERAL_06["name"], _GENERAL_06["keywords"])
    return sections


PRESETS = {
    "mining": {
        "id": "mining",
        "name": "Mining & Resources",
        "mode": "primary",
        "sections": _mining_sections(),
    },
    "general": {
        "id": "general",
        "name": "General M&A",
        "mode": "primary",
        "sections": _general_sections(),
    },
    "basic": {
        "id": "basic",
        "name": "Basic 5-Section",
        "mode": "multi",
        "sections": _clone_sections(BASIC_SECTIONS),
    },
}
PRESETS.update(SECTOR_PRESETS)


def preset_ids() -> list[str]:
    """Stable UI/CLI order: mining, general, basic, then sector packs."""
    return [key for key in PRESET_ORDER if key in PRESETS]


def list_presets() -> list[dict]:
    """Return cloned preset records in catalog order."""
    return [load_preset(key) for key in preset_ids()]


def norm_blob(text: str) -> str:
    """Lowercase and treat _, -, . as word separators."""
    return re.sub(r"[_\-.]+", " ", (text or "").lower())


def kw_hit(blob: str, keyword: str) -> bool:
    """Case-insensitive whole-word/phrase match after separator normalisation."""
    kw = norm_blob(keyword).strip()
    if not kw or not blob:
        return False
    return re.search(rf"(?<![A-Za-z0-9]){re.escape(kw)}(?![A-Za-z0-9])", blob) is not None


def _keyword_hits(blob: str, keywords: list[str]) -> list[str]:
    return [kw for kw in keywords if kw_hit(blob, kw)]


def _hit_score(hits: list[str]) -> int:
    return sum(2 + len(norm_blob(kw).split()) for kw in hits)


def load_preset(name: str | None) -> dict:
    key = (name or DEFAULT_PRESET).strip().lower()
    if key not in PRESETS:
        known = ", ".join(sorted(PRESETS))
        raise TaxonomyError(f"Unknown DD preset '{name}'. Use one of: {known}.")
    preset = PRESETS[key]
    return {
        "id": preset["id"],
        "name": preset["name"],
        "mode": preset["mode"],
        "sections": _clone_sections(preset["sections"]),
    }


def _clean_keywords(raw) -> list[str]:
    if isinstance(raw, str):
        items = [part.strip() for part in raw.split(",")]
    elif isinstance(raw, list):
        items = [str(part).strip() for part in raw]
    else:
        raise TaxonomyError("Each section needs a keywords list.")
    keywords = []
    seen = set()
    for item in items:
        if not item:
            continue
        key = item.casefold()
        if key in seen:
            continue
        seen.add(key)
        keywords.append(item)
    if not keywords:
        raise TaxonomyError("Each section needs at least one keyword.")
    if len(keywords) > MAX_KEYWORDS:
        raise TaxonomyError(f"A section can have at most {MAX_KEYWORDS} keywords.")
    return keywords


def parse_config(data) -> dict:
    """Validate a custom taxonomy object or a preset wrapper."""
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except json.JSONDecodeError as exc:
            raise TaxonomyError(f"Custom taxonomy is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise TaxonomyError("Custom taxonomy must be a JSON object.")
    if data.get("preset") and not data.get("sections"):
        return load_preset(str(data.get("preset")))
    raw_sections = data.get("sections")
    sections: list[dict] = []
    if isinstance(raw_sections, dict):
        for index, (name, keywords) in enumerate(raw_sections.items(), 1):
            sections.append({
                "id": f"{index:02d}",
                "name": str(name).strip(),
                "keywords": _clean_keywords(keywords),
            })
    elif isinstance(raw_sections, list):
        for index, item in enumerate(raw_sections, 1):
            if not isinstance(item, dict):
                raise TaxonomyError("Each custom section must be an object with name and keywords.")
            name = str(item.get("name") or "").strip()
            sections.append({
                "id": str(item.get("id") or f"{index:02d}"),
                "name": name,
                "keywords": _clean_keywords(item.get("keywords")),
            })
    else:
        raise TaxonomyError("Custom taxonomy needs a sections list or object.")
    if not sections:
        raise TaxonomyError("Custom taxonomy needs at least one section.")
    if len(sections) > MAX_SECTIONS:
        raise TaxonomyError(f"A taxonomy can have at most {MAX_SECTIONS} sections.")
    names = [item["name"] for item in sections]
    if any(not name for name in names):
        raise TaxonomyError("Each section needs a name.")
    if len(set(name.casefold() for name in names)) != len(names):
        raise TaxonomyError("Section names must be unique.")
    mode = str(data.get("mode") or "primary").strip().lower()
    if mode not in {"primary", "multi"}:
        raise TaxonomyError("Taxonomy mode must be primary or multi.")
    label = str(data.get("name") or "Custom taxonomy").strip() or "Custom taxonomy"
    return {"id": "custom", "name": label, "mode": mode, "sections": sections}


def load_config_path(path: Path) -> dict:
    target = Path(path)
    if not target.is_file():
        raise TaxonomyError(f"DD config not found: {target}")
    try:
        text = target.read_text(encoding="utf-8")
    except OSError as exc:
        raise TaxonomyError(f"Could not read DD config: {exc}") from exc
    return parse_config(text)


def resolve_taxonomy(preset: str | None = None, config=None) -> dict:
    if config is not None and config != "":
        if isinstance(config, (str, Path)) and not isinstance(config, dict):
            text = str(config).strip()
            if text.startswith("{") or text.startswith("["):
                return parse_config(text)
            return load_config_path(Path(text))
        return parse_config(config)
    return load_preset(preset)


def sections_map(taxonomy: dict) -> dict[str, list[str]]:
    return {item["name"]: list(item["keywords"]) for item in taxonomy["sections"]}


def classify_document(rel: str, content: str, taxonomy: dict) -> dict:
    """Return primary section and tags. Folder path wins, then keyword score."""
    rel_path = Path(rel)
    folder = "" if rel_path.parent.as_posix() in {".", ""} else norm_blob(rel_path.parent.as_posix())
    filename = norm_blob(rel_path.name)
    body = norm_blob(content)
    matches = []
    for index, section in enumerate(taxonomy["sections"]):
        keywords = section["keywords"]
        folder_hits = _keyword_hits(folder, keywords) if folder else []
        name_hits = _keyword_hits(filename, keywords)
        content_hits = _keyword_hits(body, keywords) if body else []
        if not (folder_hits or name_hits or content_hits):
            continue
        via = []
        if folder_hits:
            via.append("Folder")
        if name_hits:
            via.append("Filename")
        if content_hits:
            via.append("Content")
        matches.append({
            "section": section["name"],
            "via": via,
            "folder_hits": folder_hits,
            "name_hits": name_hits,
            "content_hits": content_hits,
            "order": index,
        })

    primary = ""
    if taxonomy.get("mode") != "multi" and matches:
        folder_matches = [item for item in matches if item["folder_hits"]]
        if folder_matches:
            chosen = max(
                folder_matches,
                key=lambda item: (_hit_score(item["folder_hits"]), -item["order"]),
            )
        else:
            chosen = max(
                matches,
                key=lambda item: (
                    _hit_score(item["name_hits"]) * 3 + _hit_score(item["content_hits"]),
                    -item["order"],
                ),
            )
        primary = chosen["section"]

    tags = []
    for item in matches:
        if taxonomy.get("mode") == "multi":
            role = "match"
        elif item["section"] == primary:
            role = "primary"
        else:
            role = "secondary"
        tags.append({"section": item["section"], "via": item["via"], "role": role})
    secondary = [tag["section"] for tag in tags if tag["role"] == "secondary"]
    return {"primary": primary, "secondary": secondary, "tags": tags, "mode": taxonomy.get("mode")}
