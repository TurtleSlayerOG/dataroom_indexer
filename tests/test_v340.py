"""Watermarking, Bates stamping, VDR renumbering, and the combined investor pipeline."""
from __future__ import annotations

import csv
import hashlib
import json
import shutil
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

import app
import indexer
import redaction
import vdr
import watermark

ROOT = Path(__file__).resolve().parents[1]
EM_DASH = "\u2014"
WATERMARK = "CONFIDENTIAL - Bidder A - 2026-12-19 - DO NOT DISTRIBUTE"
EMAIL = "jane.citizen@examplecorp.com"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_pdf(path: Path, pages: list[str], author: str = "") -> None:
    import pymupdf
    doc = pymupdf.open()
    for text in pages:
        page = doc.new_page()
        page.insert_text((72, 72), text)
    if author:
        doc.set_metadata({"author": author, "title": "Secret Title", "creator": "UnitTest"})
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(path))
    doc.close()


def _pdf_text(path: Path) -> str:
    import pymupdf
    doc = pymupdf.open(str(path))
    try:
        return "\n".join(page.get_text("text") or "" for page in doc)
    finally:
        doc.close()


def _pdf_pages(path: Path) -> list[str]:
    import pymupdf
    doc = pymupdf.open(str(path))
    try:
        return [page.get_text("text") or "" for page in doc]
    finally:
        doc.close()


def _grayish_pixels(path: Path) -> int:
    import pymupdf
    doc = pymupdf.open(str(path))
    try:
        pix = doc[0].get_pixmap(dpi=72, alpha=False)
        samples = pix.samples
        count = 0
        for i in range(0, len(samples), 3):
            red, green, blue = samples[i], samples[i + 1], samples[i + 2]
            if abs(red - green) < 10 and abs(green - blue) < 10 and 170 < red < 245:
                count += 1
        return count
    finally:
        doc.close()


def _write_docx(path: Path, body: str) -> None:
    import docx
    document = docx.Document()
    document.add_paragraph(body)
    document.save(path)


def _write_xlsx(path: Path, value: str) -> None:
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    ws["A1"] = value
    wb.save(path)


def _write_pptx(path: Path, value: str) -> None:
    from pptx import Presentation
    from pptx.util import Inches
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[5])
    box = slide.shapes.add_textbox(Inches(0.5), Inches(0.5), Inches(8), Inches(1.5))
    box.text_frame.text = value
    prs.save(path)


def _xml_blob(path: Path, prefix: str) -> str:
    parts: list[str] = []
    with zipfile.ZipFile(path) as zf:
        for name in zf.namelist():
            if name.startswith(prefix) and name.endswith(".xml"):
                text = zf.read(name).decode("utf-8", "replace")
                parts.append("".join(ET.fromstring(text).itertext()))
    return " ".join(parts)


class WatermarkBatesTests(unittest.TestCase):
    def test_pdf_diagonal_watermark_every_page_and_original_hash(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            room = root / "room"
            src = room / "01_Corporate" / "Board_Pack.pdf"
            _write_pdf(src, ["Page one body", "Page two body"], author="Secret Author")
            before = _sha256(src)
            out = root / "out"
            code = indexer.run_indexer(
                room, out, watermark=WATERMARK, watermark_opacity=0.18, bates_prefix="VDR-",
            )
            self.assertEqual(code, 0)
            self.assertEqual(_sha256(src), before)
            stamped = out / "investor_stamped" / "01_Corporate" / "Board_Pack.pdf"
            self.assertTrue(stamped.is_file())
            pages = _pdf_pages(stamped)
            self.assertEqual(len(pages), 2)
            for page in pages:
                self.assertIn(WATERMARK, page)
            self.assertGreater(_grayish_pixels(stamped), 50)
            html = (out / "index.html").read_text(encoding="utf-8")
            self.assertIn("Bates Range", html)
            self.assertNotIn(EM_DASH, html)

    def test_opacity_is_clamped_and_visible(self) -> None:
        self.assertEqual(watermark.clamp_opacity(0.01), 0.05)
        self.assertEqual(watermark.clamp_opacity(0.99), 0.60)
        self.assertEqual(watermark.clamp_opacity("nope"), 0.18)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            room = root / "room"
            src = room / "memo.pdf"
            _write_pdf(src, ["Opacity check"])
            out_low = root / "out_low"
            out_high = root / "out_high"
            indexer.run_indexer(room, out_low, watermark=WATERMARK, watermark_opacity=0.05)
            indexer.run_indexer(room, out_high, watermark=WATERMARK, watermark_opacity=0.60)
            low = _grayish_pixels(out_low / "investor_stamped" / "memo.pdf")
            high = _grayish_pixels(out_high / "investor_stamped" / "memo.pdf")
            self.assertGreater(low, 10)
            self.assertGreater(high, 10)

    def test_sequential_bates_across_multipage_pdfs_and_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            room = root / "room"
            first = room / "a_first.pdf"
            second = room / "b_second.pdf"
            _write_pdf(first, ["A1", "A2"])
            _write_pdf(second, ["B1", "B2", "B3"])
            before = {_sha256(first), _sha256(second)}
            out = root / "out"
            code = indexer.run_indexer(
                room, out, bates_prefix="ABC-", bates_start=7, bates_digits=3,
            )
            self.assertEqual(code, 0)
            self.assertEqual({_sha256(first), _sha256(second)}, before)
            text_a = _pdf_text(out / "investor_stamped" / "a_first.pdf")
            text_b = _pdf_text(out / "investor_stamped" / "b_second.pdf")
            self.assertIn("ABC-007", text_a)
            self.assertIn("ABC-008", text_a)
            self.assertIn("ABC-009", text_b)
            self.assertIn("ABC-011", text_b)
            manifest = out / "bates_and_watermark_manifest.csv"
            self.assertTrue(manifest.is_file())
            self.assertTrue((out / "bates_and_watermark_manifest.txt").is_file())
            with manifest.open(encoding="utf-8") as handle:
                rows = list(csv.DictReader(handle))
            by_rel = {row["Original Path"]: row for row in rows}
            self.assertEqual(by_rel["a_first.pdf"]["Bates Range"], "ABC-007 - ABC-008")
            self.assertEqual(by_rel["b_second.pdf"]["Bates Range"], "ABC-009 - ABC-011")
            self.assertEqual(by_rel["a_first.pdf"]["Page Count"], "2")
            self.assertTrue(by_rel["a_first.pdf"]["SHA-256"])
            html = (out / "index.html").read_text(encoding="utf-8")
            self.assertIn("ABC-007 - ABC-008", html)
            investor_manifest = (out / "investor_stamped" / "investor_manifest.txt").read_text(encoding="utf-8")
            self.assertIn("ABC-007 - ABC-011", investor_manifest)

    def test_office_header_footer_stamps_and_missing_pymupdf(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            room = root / "room"
            room.mkdir()
            docx_path = room / "Minutes.docx"
            xlsx_path = room / "Model.xlsx"
            pptx_path = room / "Deck.pptx"
            pdf_path = room / "Scan.pdf"
            csv_path = room / "notes.csv"
            _write_docx(docx_path, "Board pack")
            _write_xlsx(xlsx_path, "Revenue")
            _write_pptx(pptx_path, "Overview")
            _write_pdf(pdf_path, ["PDF body"])
            csv_path.write_text("a,b\n1,2\n", encoding="utf-8")
            originals = {path: _sha256(path) for path in (docx_path, xlsx_path, pptx_path, pdf_path, csv_path)}
            out = root / "out"
            code = indexer.run_indexer(room, out, watermark_bidder="Bidder A")
            self.assertEqual(code, 0)
            for path, digest in originals.items():
                self.assertEqual(_sha256(path), digest)
            stamped_docx = out / "investor_stamped" / "Minutes.docx"
            stamped_xlsx = out / "investor_stamped" / "Model.xlsx"
            stamped_pptx = out / "investor_stamped" / "Deck.pptx"
            self.assertIn("CONFIDENTIAL - Bidder A -", _xml_blob(stamped_docx, "word/"))
            self.assertIn("DO NOT DISTRIBUTE", _xml_blob(stamped_docx, "word/"))
            import openpyxl
            wb = openpyxl.load_workbook(stamped_xlsx)
            header = str(wb.active.oddHeader.center.text or "")
            self.assertIn("CONFIDENTIAL - Bidder A -", header)
            wb.close()
            self.assertIn("CONFIDENTIAL - Bidder A -", _xml_blob(stamped_pptx, "ppt/slides/"))
            with (out / "bates_and_watermark_manifest.csv").open(encoding="utf-8") as handle:
                rows = {row["Original Path"]: row for row in csv.DictReader(handle)}
            self.assertEqual(rows["Minutes.docx"]["Status"], "OFFICE_HEADER_STAMPED")
            self.assertEqual(rows["Model.xlsx"]["Status"], "OFFICE_HEADER_STAMPED")
            self.assertEqual(rows["Deck.pptx"]["Status"], "OFFICE_HEADER_STAMPED")
            self.assertEqual(rows["Scan.pdf"]["Status"], "STAMPED")
            self.assertEqual(rows["notes.csv"]["Status"], "SKIPPED_UNSUPPORTED")

            out_missing = root / "out_missing"
            with mock.patch("watermark.pymupdf_module", return_value=None), mock.patch(
                "redaction.pymupdf_module", return_value=None
            ):
                code = indexer.run_indexer(room, out_missing, watermark=WATERMARK, bates_prefix="VDR-")
            self.assertEqual(code, 0)
            self.assertFalse((out_missing / "investor_stamped" / "Scan.pdf").exists())
            txt = (out_missing / "bates_and_watermark_manifest.txt").read_text(encoding="utf-8")
            self.assertIn("PyMuPDF is not installed", txt)
            with (out_missing / "bates_and_watermark_manifest.csv").open(encoding="utf-8") as handle:
                missing_rows = {row["Original Path"]: row for row in csv.DictReader(handle)}
            self.assertEqual(missing_rows["Scan.pdf"]["Status"], "QUARANTINED")
            self.assertEqual(_sha256(pdf_path), originals[pdf_path])


class VdrNormalizeTests(unittest.TestCase):
    def test_filename_normalization_rules(self) -> None:
        name, notes = vdr.normalize_filename("Final Copy (2).docx", prefix="04.02_")
        self.assertEqual(name, "04.02_Document.docx")
        self.assertTrue(any("fallback" in item or "stripped" in item for item in notes))
        messy, messy_notes = vdr.normalize_filename("Copy of Board Minutes (1).pdf")
        self.assertEqual(messy, "Board_Minutes.pdf")
        self.assertTrue(messy_notes)
        illegal, illegal_notes = vdr.normalize_filename('Q1:Report<>#1.pdf')
        self.assertNotRegex(illegal, r'[<>:"/\\|?*#%&{}~+]')
        self.assertTrue(illegal_notes)
        long_stem = "A" * 180
        long_name, long_notes = vdr.normalize_filename(long_stem + ".pdf", prefix="01.01_")
        self.assertLessEqual(len(long_name), 100)
        self.assertTrue(any("truncated" in item for item in long_notes))
        clutter, _notes = vdr.normalize_filename("Term_Sheet_FINAL_v2_FINAL.pdf")
        self.assertNotIn("FINAL_v2_FINAL", clutter)
        self.assertIn("Term_Sheet", clutter)

    def test_vdr_tree_numbering_mapping_and_collisions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            room = root / "room"
            files = {
                "01_Corporate/Board Minutes.pdf": ["Corporate board minutes"],
                "02_Financial/2026 Financial Model.pdf": ["Financial model"],
                "03_Tax/Tax Return 2026.pdf": ["Tax return"],
                "04_Legal/Material Contracts Register.pdf": ["Legal contract"],
                "05_Tenure/Mining Lease.pdf": ["Tenure mining lease"],
                "06_Technical/Geology Report.pdf": ["Technical geology"],
                "07_Commercial/Offtake Agreement.pdf": ["Commercial offtake"],
                "08_ESG/Safety Plan.pdf": ["ESG safety"],
                "09_People/Org Chart.pdf": ["People hr org chart"],
                "10_IP/Patent Schedule.pdf": ["IP patent"],
                "11_Property/Asset Register.pdf": ["Property plant equipment"],
                "12_Financing/Debt Facility.pdf": ["Financing debt"],
                "13_Insurance/Risk Register.pdf": ["Insurance risk register"],
            }
            for rel, pages in files.items():
                _write_pdf(room / rel, pages)
            messy = room / "04_Legal" / "Final Copy (2).pdf"
            _write_pdf(messy, ["Legal leftover"])
            dup_a = room / "04_Legal" / "Board Pack.pdf"
            dup_b = room / "04_Legal" / "Board Pack (1).pdf"
            _write_pdf(dup_a, ["Legal pack a"])
            _write_pdf(dup_b, ["Legal pack b"])
            originals = {path: _sha256(path) for path in room.rglob("*.pdf")}
            out = root / "out"
            code = indexer.run_indexer(room, out, normalize_vdr=True, bates_prefix="VDR-")
            self.assertEqual(code, 0)
            for path, digest in originals.items():
                self.assertEqual(_sha256(path), digest)
            vdr_root = out / "investor_vdr"
            self.assertTrue((vdr_root / "01_Corporate_Governance").is_dir())
            self.assertTrue((vdr_root / "13_Insurance_Risk").is_dir())
            numbered = sorted(p.name for p in (vdr_root / "01_Corporate_Governance").glob("*.pdf"))
            self.assertTrue(numbered[0].startswith("01.01_"))
            legal = sorted(p.name for p in (vdr_root / "04_Legal_Litigation").glob("*.pdf"))
            self.assertTrue(any(name.startswith("04.") for name in legal))
            self.assertEqual(len(legal), len(set(legal)))
            self.assertTrue(any("Document" in name for name in legal))
            mapping = out / "vdr_path_mapping.csv"
            self.assertTrue(mapping.is_file())
            self.assertTrue((vdr_root / "vdr_path_mapping.csv").is_file())
            with mapping.open(encoding="utf-8") as handle:
                rows = list(csv.DictReader(handle))
            self.assertGreaterEqual(len(rows), 13)
            mapped = [row for row in rows if row["Normalized VDR Path"]]
            self.assertTrue(all(row["SHA-256 (Output)"] for row in mapped))
            html = (out / "index.html").read_text(encoding="utf-8")
            self.assertIn("Normalized VDR Path", html)
            self.assertIn("VDR mapped", html)
            self.assertNotIn(EM_DASH, html)
            self.assertNotIn(EM_DASH, mapping.read_text(encoding="utf-8"))

    def test_relative_vdr_out_resolves_from_cwd(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            room = root / "room"
            _write_pdf(room / "01_Corporate" / "Board.pdf", ["Board"])
            cwd = Path.cwd()
            try:
                import os
                os.chdir(root)
                code = indexer.run_indexer(
                    room, Path("out_vdr"), normalize_vdr=True, vdr_out="custom_vdr",
                )
                self.assertEqual(code, 0)
                self.assertTrue((root / "custom_vdr").is_dir())
                self.assertFalse((root / "out_vdr" / "custom_vdr").exists())
            finally:
                os.chdir(cwd)


class CombinedPipelineTests(unittest.TestCase):
    def test_redact_watermark_bates_and_vdr_together(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            room = root / "room"
            pdf = room / "01_Corporate" / "Contacts.pdf"
            _write_pdf(pdf, [f"Contact {EMAIL} for the board pack", "Second page"], author="Secret Author")
            messy = room / "04_Legal" / "Final Copy (2).docx"
            messy.parent.mkdir(parents=True, exist_ok=True)
            _write_docx(messy, f"Counsel email {EMAIL}")
            corrupt = room / "99_Misc" / "corrupt_document.pdf"
            corrupt.parent.mkdir(parents=True, exist_ok=True)
            corrupt.write_bytes(b"%PDF-1.4 this is not a valid pdf")
            originals = {path: _sha256(path) for path in room.rglob("*") if path.is_file()}
            out = root / "out"
            code = indexer.run_indexer(
                room, out,
                pii_audit=True, redact_mode="redact",
                confidential_terms="",
                watermark=WATERMARK, watermark_opacity=0.18,
                bates_prefix="VDR-", normalize_vdr=True,
            )
            self.assertEqual(code, 0)
            for path, digest in originals.items():
                self.assertEqual(_sha256(path), digest)
            investor_pdf = out / "investor_redacted" / "01_Corporate" / "Contacts.pdf"
            self.assertTrue(investor_pdf.is_file())
            text = _pdf_text(investor_pdf)
            self.assertNotIn(EMAIL, text)
            self.assertIn(WATERMARK, text)
            self.assertIn("VDR-0001", text)
            self.assertIn("VDR-0002", text)
            import pymupdf
            doc = pymupdf.open(str(investor_pdf))
            try:
                meta = doc.metadata or {}
                self.assertFalse(meta.get("author"))
                self.assertFalse(meta.get("title"))
            finally:
                doc.close()
            vdr_root = out / "investor_vdr"
            vdr_pdfs = list(vdr_root.rglob("*.pdf"))
            self.assertTrue(vdr_pdfs)
            vdr_text = _pdf_text(vdr_pdfs[0])
            self.assertNotIn(EMAIL, vdr_text)
            self.assertIn(WATERMARK, vdr_text)
            self.assertIn("VDR-0001", vdr_text)
            self.assertFalse(any("corrupt" in path.name.lower() for path in vdr_root.rglob("*")))
            mapping = (out / "vdr_path_mapping.csv").read_text(encoding="utf-8")
            self.assertIn("corrupt_document.pdf", mapping)
            self.assertIn("QUARANTINED", mapping)
            redacted_manifest = (out / "investor_redacted" / "investor_redacted_manifest.txt").read_text(encoding="utf-8")
            self.assertIn("VDR-0001", redacted_manifest)
            html = (out / "index.html").read_text(encoding="utf-8")
            self.assertIn("VDR-0001 - VDR-0002", html)
            self.assertNotIn(EM_DASH, html)
            self.assertNotIn(EM_DASH, mapping)


class AppWatermarkUiTests(unittest.TestCase):
    def test_app_controls_and_scan_summary(self) -> None:
        self.assertIn("Investor Watermark and Bates Stamping", app.APP_HTML)
        self.assertIn("Clean VDR Renumbering Export", app.APP_HTML)
        self.assertIn('id="watermarkOn"', app.APP_HTML)
        self.assertIn('id="batesOn"', app.APP_HTML)
        self.assertIn('id="normalizeVdr"', app.APP_HTML)
        self.assertIn("watermark_on", app.APP_HTML)
        self.assertNotIn(EM_DASH, app.APP_HTML)
        app.STATE.update(status="idle", done=0, total=0, current="", error=None, out_dir=None, input_dir=None)
        port = app.pick_port(8977)
        server = app.ThreadingHTTPServer(("127.0.0.1", port), app.Handler)
        app.SERVER = server
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{port}"
        out = Path(tempfile.mkdtemp(prefix="dataroom_v340_"))
        room = Path(tempfile.mkdtemp(prefix="dataroom_v340_room_"))
        try:
            _write_pdf(room / "01_Corporate" / "Board.pdf", ["Board minutes"])
            payload = {
                "input_dir": str(room),
                "out_dir": str(out),
                "deep": False,
                "restricted_terms": "confidential,privileged,draft,internal,NDA",
                "watermark_on": True,
                "watermark_bidder": "Bidder A",
                "watermark_opacity": 0.18,
                "bates_on": True,
                "bates_prefix": "VDR-",
                "bates_start": 1,
                "normalize_vdr": True,
            }
            data = json.dumps(payload).encode()
            request = urllib.request.Request(
                base + "/api/scan", data=data,
                headers={"Content-Type": "application/json"}, method="POST",
            )
            with urllib.request.urlopen(request, timeout=30) as response:
                json.loads(response.read().decode())
            status = self._wait_done(base)
            self.assertEqual(status["status"], "done", status)
            self.assertIn("Stamped:", status.get("message") or "")
            self.assertIn("Bates:", status.get("message") or "")
            self.assertIn("VDR files:", status.get("message") or "")
            self.assertTrue((out / "investor_vdr").is_dir())
            report = self._get(base + "/view/index.html")
            self.assertIn("Normalized VDR Path", report)
            self.assertNotIn(EM_DASH, report)
        finally:
            server.shutdown()
            server.server_close()
            shutil.rmtree(out, ignore_errors=True)
            shutil.rmtree(room, ignore_errors=True)

    def test_new_sources_have_no_em_dash(self) -> None:
        for path in [
            ROOT / "watermark.py", ROOT / "vdr.py", ROOT / "indexer.py", ROOT / "app.py",
            ROOT / "README.md", ROOT / "CHANGELOG.md", ROOT / "tests" / "test_v340.py",
        ]:
            text = path.read_text(encoding="utf-8")
            self.assertNotIn(EM_DASH, text, path.name)
        self.assertEqual(indexer.APP_VERSION, "3.5.0")

    def _get(self, url: str) -> str:
        with urllib.request.urlopen(url, timeout=30) as response:
            return response.read().decode("utf-8")

    def _wait_done(self, base: str) -> dict:
        import time
        last = {}
        for _ in range(80):
            with urllib.request.urlopen(base + "/api/status", timeout=10) as response:
                last = json.loads(response.read().decode())
            if last.get("status") in {"done", "error"}:
                return last
            time.sleep(0.1)
        return last


if __name__ == "__main__":
    unittest.main()
