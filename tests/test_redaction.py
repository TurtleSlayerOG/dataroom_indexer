"""PII detection, Office/CSV/PDF redaction, OCR fallback, and app upload flow."""
from __future__ import annotations

import hashlib
import io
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

import app
import indexer
import redaction

ROOT = Path(__file__).resolve().parents[1]
EM_DASH = "\u2014"
EMAIL = "jane.citizen@examplecorp.com"
PHONE = "0412 345 678"
ABN = "51 824 753 556"
TFN = "123 456 782"
BANK = "BSB 062-000 Account 12345678"
CUSTOM = "Acme Mining"
PERSON = "Jane Citizen"
SECRET_LINE = (
    f"Contact {PERSON} at {EMAIL} or {PHONE}. "
    f"ABN {ABN} TFN {TFN} {BANK}. Advisor {CUSTOM}."
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _xml_blob(path: Path, prefix: str) -> str:
    parts: list[str] = []
    with zipfile.ZipFile(path) as zf:
        for name in zf.namelist():
            if name.startswith(prefix) and name.endswith(".xml"):
                text = zf.read(name).decode("utf-8", "replace")
                parts.append("".join(ET.fromstring(text).itertext()))
    return " ".join(parts)


def _write_docx(path: Path, body: str) -> None:
    import docx
    document = docx.Document()
    document.sections[0].header.paragraphs[0].text = f"Header {EMAIL}"
    document.sections[0].footer.paragraphs[0].text = f"Footer {CUSTOM}"
    document.add_paragraph(body)
    table = document.add_table(rows=1, cols=1)
    table.cell(0, 0).text = f"Table {PHONE}"
    document.save(path)


def _write_xlsx(path: Path, value: str) -> None:
    import openpyxl
    from openpyxl.comments import Comment
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Cover"
    ws["A1"] = value
    ws["A2"] = CUSTOM
    ws["A1"].comment = Comment(f"Call {PHONE}", "Analyst")
    wb.save(path)


def _write_pptx(path: Path, value: str) -> None:
    from pptx import Presentation
    from pptx.util import Inches
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[5])
    box = slide.shapes.add_textbox(Inches(0.5), Inches(0.5), Inches(8), Inches(1.5))
    box.text_frame.text = value
    notes = slide.notes_slide
    notes.notes_text_frame.text = f"Notes {TFN} {CUSTOM}"
    prs.save(path)


def _write_text_pdf(path: Path, text: str) -> None:
    import pymupdf
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), text, fontsize=12)
    doc.save(path)
    doc.close()


def _scan_font(size: int = 36):
    from PIL import ImageFont
    candidates = (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        "C:/Windows/Fonts/arial.ttf",
        "C:/Windows/Fonts/calibri.ttf",
        "C:/Windows/Fonts/segoeui.ttf",
        "/Library/Fonts/Arial.ttf",
        "/System/Library/Fonts/Supplemental/Arial.ttf",
    )
    for candidate in candidates:
        try:
            return ImageFont.truetype(candidate, size)
        except Exception:
            continue
    return None


def _write_scanned_pdf(path: Path, text: str) -> None:
    import pymupdf
    from PIL import Image, ImageDraw
    image = Image.new("RGB", (1600, 360), "white")
    draw = ImageDraw.Draw(image)
    font = _scan_font(42)
    if font is not None:
        draw.text((48, 120), text, fill="black", font=font)
        buf = io.BytesIO()
        image.save(buf, format="PNG")
        doc = pymupdf.open()
        page = doc.new_page(width=800, height=180)
        page.insert_image(page.rect, stream=buf.getvalue())
        doc.save(path)
        doc.close()
        return
    # Built-in PDF fonts stay readable when no system TrueType font is present.
    src = pymupdf.open()
    text_page = src.new_page(width=800, height=180)
    text_page.insert_text((48, 100), text, fontsize=22)
    pix = text_page.get_pixmap(dpi=160, alpha=False)
    src.close()
    doc = pymupdf.open()
    page = doc.new_page(width=800, height=180)
    page.insert_image(page.rect, pixmap=pix)
    doc.save(path)
    doc.close()


def _pdf_text(path: Path) -> str:
    import pymupdf
    doc = pymupdf.open(path)
    try:
        return "\n".join(page.get_text("text") or "" for page in doc)
    finally:
        doc.close()


class DetectorTests(unittest.TestCase):
    def test_pii_and_custom_terms_are_detected(self) -> None:
        detector = redaction.Detector(custom_terms=f"{CUSTOM}\n{PERSON}")
        hits = detector.find(SECRET_LINE)
        cats = {hit["category"] for hit in hits}
        self.assertEqual(cats, {"email", "phone", "abn", "tfn", "bank", "custom"})
        matches = " ".join(hit["match"] for hit in hits)
        self.assertIn(EMAIL, matches)
        self.assertIn(ABN, matches)
        self.assertIn(TFN, matches)
        self.assertIn(CUSTOM, matches)
        self.assertIn(PERSON, matches)
        redacted = detector.redact_text(SECRET_LINE)
        for term in (EMAIL, PHONE, ABN, TFN, CUSTOM, PERSON, "12345678"):
            self.assertNotIn(term, redacted)
        self.assertIn("[REDACTED]", redacted)
        self.assertNotIn(EM_DASH, redacted)

    def test_category_toggles_and_invalid_checksums(self) -> None:
        email_only = redaction.Detector(categories=["email"])
        hits = email_only.find(SECRET_LINE)
        self.assertTrue(hits)
        self.assertTrue(all(hit["category"] == "email" for hit in hits))
        self.assertFalse(redaction.valid_abn("12345678901"))
        self.assertFalse(redaction.valid_tfn("123456789"))
        parsed = redaction.parse_terms("Acme Mining, Jane Citizen\nNorth Ridge Pty Ltd")
        self.assertEqual(parsed[0], "North Ridge Pty Ltd")


class OfficeRedactionTests(unittest.TestCase):
    def test_docx_xlsx_pptx_csv_redact_copies_and_leave_originals(self) -> None:
        detector = redaction.Detector(custom_terms=f"{CUSTOM}, {PERSON}")
        with tempfile.TemporaryDirectory() as tmp:
            room = Path(tmp) / "room"
            room.mkdir()
            docx_path = room / "note.docx"
            xlsx_path = room / "model.xlsx"
            pptx_path = room / "deck.pptx"
            csv_path = room / "accounts.csv"
            _write_docx(docx_path, SECRET_LINE)
            _write_xlsx(xlsx_path, SECRET_LINE)
            _write_pptx(pptx_path, SECRET_LINE)
            csv_path.write_text(f"Name,Detail\n{PERSON},{SECRET_LINE}\n", encoding="utf-8")
            originals = {path: _sha256(path) for path in (docx_path, xlsx_path, pptx_path, csv_path)}

            out_docx = Path(tmp) / "out" / "note.docx"
            out_xlsx = Path(tmp) / "out" / "model.xlsx"
            out_pptx = Path(tmp) / "out" / "deck.pptx"
            out_csv = Path(tmp) / "out" / "accounts.csv"
            self.assertTrue(redaction.redact_docx(docx_path, out_docx, detector)[0])
            self.assertTrue(redaction.redact_xlsx(xlsx_path, out_xlsx, detector)[0])
            self.assertTrue(redaction.redact_pptx(pptx_path, out_pptx, detector)[0])
            self.assertTrue(redaction.redact_csv(csv_path, out_csv, detector)[0])

            for path, digest in originals.items():
                self.assertEqual(_sha256(path), digest, path.name)

            docx_text = _xml_blob(out_docx, "word/")
            xlsx_text = _xml_blob(out_xlsx, "xl/")
            pptx_text = _xml_blob(out_pptx, "ppt/")
            csv_text = out_csv.read_text(encoding="utf-8")
            for blob in (docx_text, xlsx_text, pptx_text, csv_text):
                self.assertIn("[REDACTED]", blob)
                self.assertNotIn(EMAIL, blob)
                self.assertNotIn(CUSTOM, blob)
                self.assertNotIn(PERSON, blob)
                self.assertNotIn(EM_DASH, blob)
            self.assertNotIn(PHONE, docx_text)
            self.assertNotIn(PHONE, csv_text)


class PdfRedactionTests(unittest.TestCase):
    def test_text_layer_pdf_true_redaction_removes_extractable_terms(self) -> None:
        detector = redaction.Detector(custom_terms=CUSTOM)
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "brief.pdf"
            dest = Path(tmp) / "brief_redacted.pdf"
            _write_text_pdf(src, f"Investor brief {EMAIL} {CUSTOM} {PHONE}")
            before = _sha256(src)
            ok, reason = redaction.redact_pdf(src, dest, detector, ocr=False)
            self.assertTrue(ok, reason)
            self.assertEqual(_sha256(src), before)
            extracted = _pdf_text(dest)
            self.assertNotIn(EMAIL, extracted)
            self.assertNotIn(CUSTOM, extracted)
            self.assertNotIn(PHONE, extracted)
            self.assertIn("Investor brief", extracted)

    def test_scanned_pdf_ocr_redaction_or_graceful_fallback(self) -> None:
        detector = redaction.Detector(custom_terms=CUSTOM)
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "scan.pdf"
            dest = Path(tmp) / "scan_redacted.pdf"
            _write_scanned_pdf(src, f"{CUSTOM} {EMAIL}")
            before = _sha256(src)
            if redaction.tesseract_available():
                located, _warning = redaction.extract_located_text(src, ocr=True)
                ocr_src = " ".join(text for _loc, text in located)
                self.assertIn(CUSTOM, ocr_src)
                self.assertIn(EMAIL, ocr_src)
                ok, reason = redaction.redact_pdf(src, dest, detector, ocr=True)
                self.assertTrue(ok, reason)
                self.assertEqual(_sha256(src), before)
                extracted = _pdf_text(dest)
                self.assertNotIn(CUSTOM, extracted)
                self.assertNotIn(EMAIL, extracted)
                # Flattened page should have little or no text layer.
                self.assertFalse(extracted.strip())
                import pymupdf
                from PIL import Image
                import pytesseract
                doc = pymupdf.open(dest)
                try:
                    pix = doc[0].get_pixmap(dpi=120, alpha=False)
                    image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
                finally:
                    doc.close()
                pixels = image.load()
                blacks = sum(
                    1
                    for y in range(image.size[1])
                    for x in range(image.size[0])
                    if pixels[x, y] == (0, 0, 0)
                )
                self.assertGreater(blacks, 50)
                ocr_after = pytesseract.image_to_string(image) or ""
                self.assertNotIn(CUSTOM, ocr_after)
                self.assertNotIn(EMAIL, ocr_after)
            else:
                ok, reason = redaction.redact_pdf(src, dest, detector, ocr=True)
                self.assertFalse(ok)
                self.assertIn("Tesseract", reason)
                self.assertFalse(dest.exists())

    def test_mask_boxes_burns_black_pixels(self) -> None:
        from PIL import Image
        image = Image.new("RGB", (80, 40), "white")
        redaction.mask_boxes(image, [(10, 8, 40, 24)], pad=0)
        self.assertEqual(image.getpixel((20, 12)), (0, 0, 0))
        self.assertEqual(image.getpixel((2, 2)), (255, 255, 255))

    def test_missing_tesseract_quarantines_scanned_pdf(self) -> None:
        detector = redaction.Detector(custom_terms=CUSTOM)
        real = redaction.tesseract_available
        redaction.tesseract_available = lambda: False
        try:
            with tempfile.TemporaryDirectory() as tmp:
                src = Path(tmp) / "scan.pdf"
                dest = Path(tmp) / "out.pdf"
                _write_scanned_pdf(src, f"{CUSTOM} secret")
                ok, reason = redaction.redact_pdf(src, dest, detector, ocr=True)
                self.assertFalse(ok)
                self.assertIn("Tesseract", reason)
        finally:
            redaction.tesseract_available = real


class PipelineTests(unittest.TestCase):
    def test_flag_mode_writes_audit_chip_and_clean_folder(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            room = Path(tmp) / "room"
            corp = room / "01_Corporate"
            corp.mkdir(parents=True)
            flagged = corp / "contacts.csv"
            clean = corp / "overview.csv"
            flagged.write_text(f"Name,Email\n{PERSON},{EMAIL}\n", encoding="utf-8")
            clean.write_text("Item,Value\nStatus,Ready\n", encoding="utf-8")
            before = _sha256(flagged)
            out = Path(tmp) / "out"
            code = indexer.run_indexer(
                room, out, pii_audit=True, redact_mode="flag",
                confidential_terms=PERSON, investor_out=out / "investor_clean",
            )
            self.assertEqual(code, 0)
            self.assertEqual(_sha256(flagged), before)
            audit_txt = (out / "redaction_audit.txt").read_text(encoding="utf-8")
            audit_csv = (out / "redaction_audit.csv").read_text(encoding="utf-8")
            html = (out / "index.html").read_text(encoding="utf-8")
            self.assertIn("Confidential Info and PII Audit", audit_txt)
            self.assertIn(EMAIL, audit_csv)
            self.assertIn("01_Corporate/contacts.csv", audit_txt)
            self.assertIn("Confidential / PII", html)
            self.assertIn("quick human check of the redaction log", html)
            self.assertNotIn(EM_DASH, html)
            self.assertNotIn(EM_DASH, audit_txt)
            clean_dir = out / "investor_clean"
            self.assertTrue((clean_dir / "01_Corporate" / "overview.csv").is_file())
            self.assertFalse((clean_dir / "01_Corporate" / "contacts.csv").exists())
            listing = (clean_dir / "quarantined_files.txt").read_text(encoding="utf-8")
            self.assertIn("contacts.csv", listing)

    def test_redact_mode_office_pdf_and_legacy_xls_quarantine(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            room = Path(tmp) / "room"
            fin = room / "02_Financial"
            fin.mkdir(parents=True)
            csv_path = fin / "accounts.csv"
            pdf_path = fin / "brief.pdf"
            xls_path = fin / "legacy.xls"
            csv_path.write_text(f"Name,Email\n{PERSON},{EMAIL}\n", encoding="utf-8")
            _write_text_pdf(pdf_path, f"Wire to {EMAIL} {CUSTOM}")
            xls_path.write_bytes(b"legacy-xls-placeholder")
            hashes = {path: _sha256(path) for path in (csv_path, pdf_path, xls_path)}
            out = Path(tmp) / "out"
            code = indexer.run_indexer(
                room, out, redact_mode="redact", confidential_terms=f"{CUSTOM},{PERSON}",
            )
            self.assertEqual(code, 0)
            for path, digest in hashes.items():
                self.assertEqual(_sha256(path), digest)
            investor = out / "investor_redacted"
            redacted_csv = (investor / "02_Financial" / "accounts.csv").read_text(encoding="utf-8")
            self.assertNotIn(EMAIL, redacted_csv)
            self.assertNotIn(PERSON, redacted_csv)
            self.assertIn("[REDACTED]", redacted_csv)
            extracted = _pdf_text(investor / "02_Financial" / "brief.pdf")
            self.assertNotIn(EMAIL, extracted)
            self.assertNotIn(CUSTOM, extracted)
            self.assertFalse((investor / "02_Financial" / "legacy.xls").exists())
            audit = (out / "redaction_audit.txt").read_text(encoding="utf-8")
            manifest = (investor / "investor_redacted_manifest.txt").read_text(encoding="utf-8")
            self.assertIn("legacy.xls", audit)
            self.assertIn("manual review", audit.lower())
            self.assertIn("legacy.xls", manifest)
            html = (out / "index.html").read_text(encoding="utf-8")
            self.assertIn("Confidential / PII", html)


class AppRedactionFlowTests(unittest.TestCase):
    def test_upload_scan_with_pii_audit_and_redacted_copy(self) -> None:
        self.assertIn('id="piiAudit"', app.APP_HTML)
        self.assertIn("Generate Auto-Redacted Investor Copy", app.APP_HTML)
        self.assertIn("OCR Redaction for Scanned PDFs", app.APP_HTML)
        self.assertIn("confidentialTerms", app.APP_HTML)
        app.STATE.update(status="idle", done=0, total=0, current="", error=None, out_dir=None, input_dir=None)
        port = app.pick_port(8965)
        server = app.ThreadingHTTPServer(("127.0.0.1", port), app.Handler)
        app.SERVER = server
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{port}"
        out = Path(tempfile.mkdtemp(prefix="dataroom_redact_"))
        try:
            csv_bytes = f"Name,Email\n{PERSON},{EMAIL}\n".encode()
            payload = _multipart([
                ("01_Corporate/Investor_Contacts.csv", "Investor_Contacts.csv", csv_bytes),
            ])
            staged = self._post_upload(base, *payload)
            session = Path(staged["input_dir"])
            stored = session / "01_Corporate" / "Investor_Contacts.csv"
            before = stored.read_bytes()
            self._post_json(base + "/api/scan", {
                "input_dir": str(session),
                "out_dir": str(out),
                "deep": False,
                "restricted_terms": "confidential,privileged,draft,internal,NDA",
                "pii_audit": True,
                "redact_copy": True,
                "redact_ocr": False,
                "confidential_terms": PERSON,
                "pii_categories": ["email", "phone", "abn", "tfn", "bank", "custom"],
            })
            status = self._wait_done(base)
            self.assertEqual(status["status"], "done", status)
            self.assertTrue(status.get("audit_txt"))
            self.assertIn("investor_redacted", status.get("investor_out") or "")
            self.assertEqual(stored.read_bytes(), before)
            report = self._get(base + "/view/index.html")
            self.assertIn("Confidential / PII", report)
            audit = self._get(base + "/view/redaction_audit.txt")
            self.assertIn(EMAIL, audit)
            redacted = (out / "investor_redacted" / "01_Corporate" / "Investor_Contacts.csv").read_text(encoding="utf-8")
            self.assertNotIn(EMAIL, redacted)
            self.assertIn("[REDACTED]", redacted)
        finally:
            server.shutdown()
            server.server_close()
            app.clear_upload_sessions()
            shutil.rmtree(out, ignore_errors=True)

    def _post_upload(self, base: str, content_type: str, body: bytes) -> dict:
        request = urllib.request.Request(
            base + "/api/upload", data=body, headers={"Content-Type": content_type}, method="POST"
        )
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read().decode())

    def _post_json(self, url: str, payload: dict) -> dict:
        data = json.dumps(payload).encode()
        request = urllib.request.Request(
            url, data=data, headers={"Content-Type": "application/json"}, method="POST"
        )
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return json.loads(response.read().decode())
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode()
            self.fail(f"{url} -> {exc.code} {detail}")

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


class QaRegressionTests(unittest.TestCase):
    def test_bsb_account_and_labelled_account_are_fully_redacted(self) -> None:
        detector = redaction.Detector()
        samples = [
            "BSB 062-000 12345678",
            "BSB 062-000 Account 12345678",
            "BSB 062-000 Acct No. 12345678",
            "Account No: 12345678",
            "Acct: 12345678",
        ]
        for sample in samples:
            redacted = detector.redact_text(sample)
            self.assertNotIn("12345678", redacted, sample)
            self.assertNotIn("062-000", redacted, sample)
            self.assertIn("[REDACTED]", redacted)
        with tempfile.TemporaryDirectory() as tmp:
            room = Path(tmp) / "room"
            room.mkdir()
            csv_path = room / "bank.csv"
            csv_path.write_text("Detail\nBSB 062-000 12345678\nAccount No: 12345678\n", encoding="utf-8")
            docx_path = room / "bank.docx"
            _write_docx(docx_path, "Pay BSB 062-000 12345678")
            xlsx_path = room / "bank.xlsx"
            import openpyxl
            from openpyxl.comments import Comment
            wb = openpyxl.Workbook()
            wb.active["A1"] = "Account"
            wb.active["A1"].comment = Comment("BSB 062-000 12345678", "Analyst")
            wb.save(xlsx_path)
            pdf_path = room / "bank.pdf"
            _write_text_pdf(pdf_path, "BSB 062-000 12345678")
            out = Path(tmp) / "out"
            self.assertEqual(indexer.run_indexer(room, out, redact_mode="redact"), 0)
            investor = out / "investor_redacted"
            csv_text = (investor / "bank.csv").read_text(encoding="utf-8")
            self.assertNotIn("12345678", csv_text)
            self.assertNotIn("12345678", _xml_blob(investor / "bank.docx", "word/"))
            self.assertNotIn("12345678", _xml_blob(investor / "bank.xlsx", "xl/"))
            self.assertNotIn("12345678", _pdf_text(investor / "bank.pdf"))

    def test_labelled_tfn_is_redacted_even_when_checksum_fails(self) -> None:
        self.assertFalse(redaction.valid_tfn("123456789"))
        detector = redaction.Detector()
        for sample in ("TFN: 123 456 789", "Tax File Number 123456789"):
            redacted = detector.redact_text(sample)
            self.assertNotIn("123456789", redacted.replace(" ", ""))
            self.assertNotIn("123 456 789", redacted)
        self.assertEqual(detector.redact_text("123456789"), "123456789")
        with tempfile.TemporaryDirectory() as tmp:
            room = Path(tmp) / "room"
            room.mkdir()
            (room / "tfn.csv").write_text("Label,Value\nTFN,123456789\n", encoding="utf-8")
            _write_docx(room / "tfn.docx", "TFN: 123 456 789")
            _write_pptx(room / "tfn.pptx", "Tax File Number 123456789")
            import openpyxl
            wb = openpyxl.Workbook()
            wb.active["A1"] = "TFN"
            wb.active["B1"] = 123456789
            wb.save(room / "tfn.xlsx")
            _write_text_pdf(room / "tfn.pdf", "Tax File Number 123456789")
            out = Path(tmp) / "out"
            self.assertEqual(indexer.run_indexer(room, out, redact_mode="redact"), 0)
            investor = out / "investor_redacted"
            self.assertNotIn("123456789", (investor / "tfn.csv").read_text(encoding="utf-8"))
            self.assertNotIn("123 456 789", _xml_blob(investor / "tfn.docx", "word/"))
            self.assertNotIn("123456789", _xml_blob(investor / "tfn.xlsx", "xl/"))
            self.assertNotIn("123456789", _pdf_text(investor / "tfn.pdf"))
            self.assertNotIn("123456789", _xml_blob(investor / "tfn.pptx", "ppt/"))

    def test_word_table_cells_across_rows_are_redacted(self) -> None:
        import docx
        detector = redaction.Detector(custom_terms=f"{CUSTOM}, {PERSON}")
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "table.docx"
            dest = Path(tmp) / "table_redacted.docx"
            document = docx.Document()
            table = document.add_table(rows=3, cols=2)
            table.cell(0, 0).text = "Name"
            table.cell(0, 1).text = "Contact"
            table.cell(1, 0).text = PERSON
            table.cell(1, 1).text = EMAIL
            table.cell(2, 0).text = CUSTOM
            table.cell(2, 1).text = "BSB 062-000 12345678"
            document.save(src)
            before = _sha256(src)
            self.assertTrue(redaction.redact_docx(src, dest, detector)[0])
            self.assertEqual(_sha256(src), before)
            blob = _xml_blob(dest, "word/")
            for term in (PERSON, EMAIL, CUSTOM, "12345678"):
                self.assertNotIn(term, blob)
            self.assertIn("[REDACTED]", blob)

    def test_word_textbox_and_header_table_are_redacted(self) -> None:
        import docx
        from docx.oxml import parse_xml
        detector = redaction.Detector(custom_terms=CUSTOM)
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "boxes.docx"
            dest = Path(tmp) / "boxes_redacted.docx"
            document = docx.Document()
            document.add_paragraph("Body clean")
            header = document.sections[0].header
            header.paragraphs[0].text = "Header"
            table = header.add_table(1, 1, width=docx.shared.Inches(4))
            table.cell(0, 0).text = f"Header table {EMAIL}"
            document.save(src)
            textbox = (
                '<w:p xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
                'xmlns:v="urn:schemas-microsoft-com:vml">'
                "<w:r><w:pict><v:rect><v:textbox><w:txbxContent>"
                f"<w:p><w:r><w:t>Text box {CUSTOM} {EMAIL}</w:t></w:r></w:p>"
                "</w:txbxContent></v:textbox></v:rect></w:pict></w:r></w:p>"
            )
            with zipfile.ZipFile(src, "r") as zin:
                xml = zin.read("word/document.xml")
                root = ET.fromstring(xml)
                body = root.find("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}body")
                body.insert(-1, ET.fromstring(textbox))
                new_xml = ET.tostring(root, encoding="utf-8", xml_declaration=True)
                buf = io.BytesIO()
                with zipfile.ZipFile(buf, "w") as zout:
                    for item in zin.infolist():
                        data = new_xml if item.filename == "word/document.xml" else zin.read(item.filename)
                        zout.writestr(item, data)
            src.write_bytes(buf.getvalue())
            located, _warning = redaction.extract_located_text(src)
            joined = " ".join(text for _loc, text in located)
            self.assertIn(EMAIL, joined)
            self.assertIn(CUSTOM, joined)
            self.assertTrue(redaction.redact_docx(src, dest, detector)[0])
            blob = _xml_blob(dest, "word/")
            self.assertNotIn(EMAIL, blob)
            self.assertNotIn(CUSTOM, blob)
            count, _summary, full = indexer.parse_file(dest, "01_Corporate", deep=True)
            self.assertNotIn(EMAIL, full)
            src_count, _s, src_full = indexer.parse_file(src, "01_Corporate", deep=True)
            self.assertIn(EMAIL, src_full)
            self.assertIn(CUSTOM, src_full)

    def test_excel_headers_defined_names_numeric_cells_and_metadata(self) -> None:
        import openpyxl
        from openpyxl.workbook.defined_name import DefinedName
        detector = redaction.Detector()
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "meta.xlsx"
            dest = Path(tmp) / "meta_redacted.xlsx"
            wb = openpyxl.Workbook()
            wb.properties.creator = EMAIL
            wb.properties.lastModifiedBy = EMAIL
            ws = wb.active
            ws["A1"] = "TFN"
            ws["B1"] = 123456789
            ws["A2"] = "Amount"
            ws["B2"] = 132106.94
            ws.oddHeader.center.text = f"Header {EMAIL}"
            ws.oddFooter.center.text = "Footer Acct: 12345678"
            wb.defined_names.add(DefinedName(name="ContactEmail", attr_text=f'"{EMAIL}"'))
            wb.save(src)
            located, _warning = redaction.extract_located_text(src)
            joined = " ".join(text for _loc, text in located)
            self.assertIn(EMAIL, joined)
            self.assertIn("123456789", joined)
            self.assertTrue(redaction.redact_xlsx(src, dest, detector)[0])
            blob = _xml_blob(dest, "xl/") + _xml_blob(dest, "docProps/")
            self.assertNotIn(EMAIL, blob)
            self.assertNotIn("123456789", blob)
            self.assertNotIn("12345678", blob)
            self.assertIn("132106.94", blob)

    def test_powerpoint_metadata_is_audited_and_scrubbed(self) -> None:
        from pptx import Presentation
        detector = redaction.Detector()
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "deck.pptx"
            dest = Path(tmp) / "deck_redacted.pptx"
            prs = Presentation()
            prs.core_properties.author = EMAIL
            prs.core_properties.last_modified_by = EMAIL
            prs.core_properties.comments = f"Owner {EMAIL}"
            slide = prs.slides.add_slide(prs.slide_layouts[5])
            slide.shapes.title.text = "Clean title"
            prs.save(src)
            located, _warning = redaction.extract_located_text(src)
            joined = " ".join(text for _loc, text in located)
            self.assertIn(EMAIL, joined)
            self.assertTrue(redaction.redact_pptx(src, dest, detector)[0])
            blob = _xml_blob(dest, "docProps/") + _xml_blob(dest, "ppt/")
            self.assertNotIn(EMAIL, blob)

    def test_metadata_only_files_are_flagged_and_scrubbed_in_investor_copy(self) -> None:
        import pymupdf
        import docx
        import openpyxl
        from pptx import Presentation
        with tempfile.TemporaryDirectory() as tmp:
            room = Path(tmp) / "room"
            room.mkdir()
            pdf = room / "meta.pdf"
            doc = pymupdf.open()
            page = doc.new_page()
            page.insert_text((72, 72), "No body secrets here")
            doc.set_metadata({"author": EMAIL, "creator": EMAIL, "producer": "Lab", "title": "Meta"})
            doc.save(pdf)
            doc.close()
            document = docx.Document()
            document.add_paragraph("No body secrets here")
            document.core_properties.author = EMAIL
            document.save(room / "meta.docx")
            wb = openpyxl.Workbook()
            wb.properties.creator = EMAIL
            wb.active["A1"] = "Clean"
            wb.save(room / "meta.xlsx")
            prs = Presentation()
            prs.core_properties.author = EMAIL
            prs.slides.add_slide(prs.slide_layouts[5]).shapes.title.text = "Clean"
            prs.save(room / "meta.pptx")
            hashes = {path: _sha256(path) for path in room.iterdir()}
            out = Path(tmp) / "out"
            self.assertEqual(indexer.run_indexer(room, out, redact_mode="redact"), 0)
            audit = (out / "redaction_audit.txt").read_text(encoding="utf-8")
            self.assertIn("FLAG: meta.pdf", audit)
            self.assertIn("FLAG: meta.docx", audit)
            self.assertIn(EMAIL, audit)
            investor = out / "investor_redacted"
            for name in ("meta.pdf", "meta.docx", "meta.xlsx", "meta.pptx"):
                self.assertEqual(_sha256(room / name), hashes[room / name])
                blob = ""
                path = investor / name
                self.assertTrue(path.is_file(), name)
                if name.endswith(".pdf"):
                    meta = pymupdf.open(path).metadata or {}
                    blob = " ".join(str(v) for v in meta.values() if v)
                    self.assertNotIn(EMAIL, _pdf_text(path))
                elif name.endswith(".docx"):
                    blob = _xml_blob(path, "docProps/")
                elif name.endswith(".xlsx"):
                    blob = _xml_blob(path, "docProps/")
                else:
                    blob = _xml_blob(path, "docProps/")
                self.assertNotIn(EMAIL, blob, name)

    def test_financial_amount_132106_is_not_treated_as_phone(self) -> None:
        detector = redaction.Detector()
        sample = "Closing balance 132106.94 and amount 132106"
        self.assertEqual(detector.find(sample), [])
        self.assertEqual(detector.redact_text("132106.94"), "132106.94")
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "figures.csv"
            dest = Path(tmp) / "figures_redacted.csv"
            src.write_text("Item,Amount\nRevenue,132106.94\n", encoding="utf-8")
            self.assertTrue(redaction.redact_csv(src, dest, detector)[0])
            text = dest.read_text(encoding="utf-8")
            self.assertIn("132106.94", text)
            self.assertNotIn("[REDACTED]", text)

    def test_scanned_pdf_redacts_bsb_account_and_labelled_tfn(self) -> None:
        if not redaction.tesseract_available():
            self.skipTest("tesseract is not installed")
        detector = redaction.Detector()
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "scan.pdf"
            dest = Path(tmp) / "scan_redacted.pdf"
            _write_scanned_pdf(src, "BSB 062-000 12345678 TFN: 123456789")
            located, _warning = redaction.extract_located_text(src, ocr=True)
            ocr_text = " ".join(text for _loc, text in located)
            self.assertTrue("12345678" in ocr_text or "062-000" in ocr_text or "TFN" in ocr_text)
            self.assertTrue(redaction.redact_pdf(src, dest, detector, ocr=True)[0])
            import pymupdf
            from PIL import Image
            import pytesseract
            doc = pymupdf.open(dest)
            try:
                pix = doc[0].get_pixmap(dpi=140, alpha=False)
                image = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            finally:
                doc.close()
            ocr_after = pytesseract.image_to_string(image) or ""
            self.assertNotIn("12345678", ocr_after)
            self.assertNotIn("123456789", ocr_after)

    def test_line_wrapped_pdf_email_is_detected_and_redacted(self) -> None:
        import pymupdf
        detector = redaction.Detector()
        wrapped = "jane.smith@\nexample-target.com.au"
        hits = detector.find_with_normalized(wrapped)
        self.assertTrue(any(hit["category"] == "email" for hit in hits))
        self.assertIn("[REDACTED]", detector.redact_text(wrapped))
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "wrap.pdf"
            dest = Path(tmp) / "wrap_redacted.pdf"
            doc = pymupdf.open()
            page = doc.new_page()
            page.insert_text((72, 72), "Contact jane.smith@")
            page.insert_text((72, 90), "example-target.com.au for access")
            doc.save(src)
            doc.close()
            extracted = _pdf_text(src)
            located, _warning = redaction.extract_located_text(src)
            joined = " ".join(text for _loc, text in located)
            self.assertTrue(
                "jane.smith@" in extracted or "jane.smith@" in joined
            )
            audit = redaction.audit_file(src, "wrap.pdf", detector)
            self.assertGreaterEqual(audit["hit_count"], 1, audit)
            self.assertTrue(redaction.redact_pdf(src, dest, detector)[0])
            redacted_text = _pdf_text(dest)
            self.assertNotIn("jane.smith@", redacted_text)
            self.assertNotIn("example-target.com.au", redacted_text)
            self.assertNotIn("jane.smith@example-target.com.au", redacted_text)

    def test_excel_adjacent_numeric_account_cell_is_redacted(self) -> None:
        import openpyxl
        detector = redaction.Detector()
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "Management_Accounts_FY26.xlsx"
            dest = Path(tmp) / "redacted.xlsx"
            wb = openpyxl.Workbook()
            ws = wb.active
            ws.title = "P&L1"
            ws["F3"] = "Account number"
            ws["G3"] = 12345678
            wb.save(src)
            audit = redaction.audit_file(src, src.name, detector)
            self.assertTrue(any("12345678" in (hit.get("match") or "") for hit in audit["hits"]))
            self.assertTrue(redaction.redact_xlsx(src, dest, detector)[0])
            redacted = openpyxl.load_workbook(dest)
            self.assertEqual(redacted["P&L1"]["G3"].value, "[REDACTED]")
            self.assertNotEqual(redacted["P&L1"]["G3"].value, 12345678)
            redacted.close()

    def test_refund_account_bsb_without_literal_bsb_word_is_fully_redacted(self) -> None:
        detector = redaction.Detector()
        sample = "Refund account 062-000 12345678"
        redacted = detector.redact_text(sample)
        self.assertNotIn("062-000", redacted)
        self.assertNotIn("12345678", redacted)
        self.assertIn("[REDACTED]", redacted)
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "Income_Tax_Return_FY25.pdf"
            dest = Path(tmp) / "redacted.pdf"
            _write_text_pdf(src, sample)
            self.assertTrue(redaction.redact_pdf(src, dest, detector)[0])
            extracted = _pdf_text(dest)
            self.assertNotIn("062-000", extracted)
            self.assertNotIn("12345678", extracted)

    def test_app_status_wraps_long_paths(self) -> None:
        self.assertIn("overflow-wrap:anywhere", app.APP_HTML.replace(" ", ""))
        self.assertIn("word-break:break-word", app.APP_HTML.replace(" ", ""))
        self.assertIn(".status{", app.APP_HTML)

    def test_relative_investor_out_resolves_from_cwd(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            room = root / "room"
            room.mkdir()
            (room / "note.csv").write_text("Name,Email\nJane,jane.citizen@examplecorp.com\n", encoding="utf-8")
            cwd = Path.cwd()
            try:
                import os
                os.chdir(root)
                out = Path("out_flag_v2")
                code = indexer.run_indexer(
                    room, out, pii_audit=True, redact_mode="flag",
                    investor_out="out_flag_v2/investor_clean",
                )
                self.assertEqual(code, 0)
                self.assertTrue((root / "out_flag_v2" / "investor_clean").is_dir())
                self.assertFalse((root / "out_flag_v2" / "out_flag_v2" / "investor_clean").exists())
                code2 = indexer.run_indexer(
                    room, Path("out_default"), redact_mode="redact",
                )
                self.assertEqual(code2, 0)
                self.assertTrue((root / "out_default" / "investor_redacted").is_dir())
            finally:
                os.chdir(cwd)

    def test_deep_index_includes_pptx_notes_and_favicon_is_handled(self) -> None:
        from pptx import Presentation
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "notes.pptx"
            prs = Presentation()
            slide = prs.slides.add_slide(prs.slide_layouts[5])
            slide.shapes.title.text = "Slide title"
            slide.notes_slide.notes_text_frame.text = "SPEAKER NOTE MARKER"
            prs.save(path)
            _count, _summary, full = indexer.parse_file(path, "01_Corporate", deep=True)
            self.assertIn("SPEAKER NOTE MARKER", full)
        self.assertIn('rel="icon"', app.APP_HTML)
        self.assertIn('rel="icon"', indexer._DASHBOARD_HTML)
        port = app.pick_port(8975)
        server = app.ThreadingHTTPServer(("127.0.0.1", port), app.Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/favicon.ico", timeout=10) as response:
                self.assertEqual(response.status, 204)
        finally:
            server.shutdown()
            server.server_close()


def _multipart(files: list[tuple[str, str, bytes]]) -> tuple[str, bytes]:
    boundary = "----DataRoomBoundary7"
    chunks: list[bytes] = []
    for rel, filename, content in files:
        chunks.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="relpath"\r\n\r\n{rel}\r\n'.encode()
        )
        header = (
            f'--{boundary}\r\n'
            f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
            f'Content-Type: application/octet-stream\r\n\r\n'
        )
        chunks.append(header.encode() + content + b"\r\n")
    chunks.append(f"--{boundary}--\r\n".encode())
    return f"multipart/form-data; boundary={boundary}", b"".join(chunks)


if __name__ == "__main__":
    unittest.main()
