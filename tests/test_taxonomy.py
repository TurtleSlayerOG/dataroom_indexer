"""13-section presets, primary tags, custom taxonomy JSON, and exports."""
from __future__ import annotations

import json
import tempfile
import unittest
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

import indexer
import taxonomy

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "sample_room"
EM_DASH = "\u2014"


def _xml_blob(path: Path, prefix: str) -> str:
    parts: list[str] = []
    with zipfile.ZipFile(path) as zf:
        for name in zf.namelist():
            if name.startswith(prefix) and name.endswith(".xml"):
                text = zf.read(name).decode("utf-8", "replace")
                parts.append("".join(ET.fromstring(text).itertext()))
    return " ".join(parts)


class PresetTests(unittest.TestCase):
    def test_mining_and_general_have_thirteen_sections(self) -> None:
        mining = taxonomy.load_preset("mining")
        general = taxonomy.load_preset("general")
        basic = taxonomy.load_preset("basic")
        self.assertEqual(taxonomy.DEFAULT_PRESET, "mining")
        self.assertEqual(len(mining["sections"]), 13)
        self.assertEqual(len(general["sections"]), 13)
        self.assertEqual(len(basic["sections"]), 5)
        self.assertEqual(mining["sections"][0]["name"], "01 Corporate & Governance")
        self.assertEqual(mining["sections"][4]["name"], "05 Tenure, Permits & Royalties")
        self.assertEqual(mining["sections"][5]["name"], "06 Technical & Geology")
        self.assertEqual(general["sections"][4]["name"], "05 Regulatory, Permits & Licences")
        self.assertEqual(general["sections"][5]["name"], "06 Operations & Technical")
        self.assertIn("royalty", mining["sections"][4]["keywords"])
        self.assertIn("jorc", mining["sections"][5]["keywords"])
        self.assertIn("licensing", general["sections"][4]["keywords"])
        self.assertIn("operations", general["sections"][5]["keywords"])
        self.assertEqual([s["name"] for s in basic["sections"]], [
            "Corporate", "Financial", "Legal", "Technical", "ESG",
        ])
        self.assertEqual(basic["mode"], "multi")
        self.assertEqual(mining["mode"], "primary")

    def test_unknown_preset_is_rejected(self) -> None:
        with self.assertRaises(taxonomy.TaxonomyError):
            taxonomy.load_preset("spaceship")


class PrimaryTagTests(unittest.TestCase):
    def test_folder_match_wins_and_secondary_does_not_inflate_counts(self) -> None:
        mining = taxonomy.load_preset("mining")
        classified = taxonomy.classify_document(
            "01_Corporate/Board_Minutes_DRAFT.pdf",
            "The board noted outstanding litigation risk and a tax return.",
            mining,
        )
        self.assertEqual(classified["primary"], "01 Corporate & Governance")
        self.assertIn("04 Legal & Litigation", classified["secondary"])
        self.assertIn("03 Tax", classified["secondary"])
        self.assertNotIn("01 Corporate & Governance", classified["secondary"])

        with tempfile.TemporaryDirectory() as tmp:
            room = Path(tmp) / "room"
            corp = room / "01_Corporate"
            misc = room / "99_Misc"
            corp.mkdir(parents=True)
            misc.mkdir(parents=True)
            # Minimal docx so deep content is available without a PDF writer.
            _write_docx(corp / "Board_Note.docx", "Board minutes. Outstanding litigation and a tax return.")
            _write_docx(misc / "Dispute_Note.docx", "Outstanding litigation claim.")
            out = Path(tmp) / "out"
            code = indexer.run_indexer(room, out, deep=True, dd_preset="mining")
            self.assertEqual(code, 0)
            gaps = (out / "dd_gap_checklist.txt").read_text(encoding="utf-8")
            self.assertIn("Taxonomy: Mining & Resources", gaps)
            self.assertIn("01 Corporate & Governance: PRESENT (1 file(s))", gaps)
            self.assertIn("04 Legal & Litigation: PRESENT (1 file(s))", gaps)
            self.assertIn("03 Tax: MISSING (0 file(s))", gaps)
            self.assertIn("Cross-topic hits:", gaps)
            html = (out / "index.html").read_text(encoding="utf-8")
            self.assertIn('"dd_total": 13', html)
            self.assertIn("01 Corporate & Governance", html)
            self.assertNotIn(EM_DASH, html)
            self.assertNotIn(EM_DASH, gaps)

    def test_basic_preset_keeps_legacy_gap_lines(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            self.assertEqual(indexer.run_indexer(SAMPLE, out, dd_preset="basic"), 0)
            gaps = (out / "dd_gap_checklist.txt").read_text(encoding="utf-8")
            self.assertIn("Legal: MISSING", gaps)
            self.assertIn("ESG: MISSING", gaps)
            self.assertIn("Corporate: PRESENT", gaps)


class CustomTaxonomyTests(unittest.TestCase):
    def test_custom_json_file_drives_sections(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "deal.json"
            config.write_text(json.dumps({
                "name": "Pilot deal",
                "mode": "primary",
                "sections": [
                    {"name": "Alpha Bucket", "keywords": ["alpha", "board"]},
                    {"name": "Beta Bucket", "keywords": ["beta", "tax"]},
                ],
            }), encoding="utf-8")
            room = Path(tmp) / "room"
            room.mkdir()
            (room / "Alpha_Board.csv").write_text("Item,Value\nBoard,1\n", encoding="utf-8")
            out = Path(tmp) / "out"
            code = indexer.run_indexer(room, out, dd_config=config)
            self.assertEqual(code, 0)
            gaps = (out / "dd_gap_checklist.txt").read_text(encoding="utf-8")
            self.assertIn("Taxonomy: Pilot deal", gaps)
            self.assertIn("Alpha Bucket: PRESENT (1 file(s))", gaps)
            self.assertIn("Beta Bucket: MISSING (0 file(s))", gaps)
            html = (out / "index.html").read_text(encoding="utf-8")
            self.assertIn('"dd_total": 2', html)
            self.assertIn("Pilot deal", html)

    def test_invalid_custom_json_returns_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "bad.json"
            config.write_text("{not json", encoding="utf-8")
            out = Path(tmp) / "out"
            code = indexer.run_indexer(SAMPLE, out, dd_config=config)
            self.assertEqual(code, 1)
            self.assertFalse((out / "index.html").exists())


class TaxonomyExportTests(unittest.TestCase):
    def test_exports_include_thirteen_section_scorecard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "out"
            code = indexer.run_indexer(
                SAMPLE, out, deep=True, dd_preset="mining",
                export_docx="", export_pptx="",
            )
            self.assertEqual(code, 0)
            doc_text = _xml_blob(out / "dd_readiness.docx", "word/")
            ppt_text = _xml_blob(out / "dd_readiness.pptx", "ppt/slides/")
            for blob in (doc_text, ppt_text):
                self.assertIn("01 Corporate & Governance", blob)
                self.assertIn("13 Insurance & Risk", blob)
                self.assertIn("Mining & Resources", blob)
                self.assertIn("DD Readiness Scorecard", blob)
                self.assertNotIn(EM_DASH, blob)
            self.assertIn("/13", doc_text)


def _write_docx(path: Path, text: str) -> None:
    import docx
    document = docx.Document()
    document.add_paragraph(text)
    document.save(path)


if __name__ == "__main__":
    unittest.main()
