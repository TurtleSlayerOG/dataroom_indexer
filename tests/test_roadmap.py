"""Roadmap checks for xlsx parsing, rich extractors, Office export, uploads, and Windows scripts."""
from __future__ import annotations

import io
import json
import threading
import unittest
import urllib.error
import urllib.request
import zipfile
import xml.etree.ElementTree as ET
from contextlib import redirect_stderr
from pathlib import Path

import app
import indexer

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "sample_room"
TABLE_PDF = Path(__file__).resolve().parent / "fixtures" / "two_col_table.pdf"
EM_DASH = "\u2014"


def _xml_blob(path: Path, prefix: str) -> str:
    parts: list[str] = []
    with zipfile.ZipFile(path) as zf:
        for name in zf.namelist():
            if name.startswith(prefix) and name.endswith(".xml"):
                text = zf.read(name).decode("utf-8", "replace")
                parts.append("".join(ET.fromstring(text).itertext()))
    return " ".join(parts)


def _write_numbers_xlsx(path: Path) -> None:
    """Hand-built workbook: shared string, number, cached formula string, duplicate header."""
    content_types = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>
<Override PartName="/xl/worksheets/sheet2.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>
<Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/>
</Types>"""
    rels = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>
</Relationships>"""
    wb_rels = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>
<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet2.xml"/>
<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml"/>
</Relationships>"""
    workbook = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
<sheets>
<sheet name="Cover" sheetId="1" r:id="rId1"/>
<sheet name="Cover Copy" sheetId="2" r:id="rId2"/>
</sheets>
</workbook>"""
    shared = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="1" uniqueCount="1">
<si><t>Shared Title</t></si>
</sst>"""
    sheet1 = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
<sheetData>
<row r="1"><c r="A1" t="s"><v>0</v></c></row>
<row r="2"><c r="A2"><v>12345.5</v></c></row>
<row r="3"><c r="A3" t="n"><v>7</v></c></row>
<row r="4"><c r="A4" t="str"><f>CONCATENATE("A","B")</f><v>Cached EBITDA</v></c></row>
<row r="5"><c r="A5" t="inlineStr"><is><t>Inline Note</t></is></c></row>
</sheetData>
</worksheet>"""
    sheet2 = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
<sheetData>
<row r="1"><c r="A1" t="s"><v>0</v></c></row>
<row r="2"><c r="B2"><v>99</v></c></row>
</sheetData>
</worksheet>"""
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", rels)
        zf.writestr("xl/workbook.xml", workbook)
        zf.writestr("xl/_rels/workbook.xml.rels", wb_rels)
        zf.writestr("xl/sharedStrings.xml", shared)
        zf.writestr("xl/worksheets/sheet1.xml", sheet1)
        zf.writestr("xl/worksheets/sheet2.xml", sheet2)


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


class XlsxParsingTests(unittest.TestCase):
    def test_stdlib_numbers_formula_cache_and_header_dedup(self) -> None:
        with self._tmpdir() as tmp:
            path = Path(tmp) / "model.xlsx"
            _write_numbers_xlsx(path)
            summary, deep, sheets = indexer._xlsx_stdlib(path)
            self.assertEqual(sheets, 2)
            for blob in (summary, deep):
                self.assertIn("12345.5", blob)
                self.assertIn("Cached EBITDA", blob)
                self.assertIn("Inline Note", blob)
                self.assertEqual(blob.count("Shared Title"), 1)
            self.assertIn("99", deep)
            count, shown, full = indexer.parse_file(path, "02_Financial", deep=True)
            self.assertEqual(count, "2 sheets")
            self.assertIn("12345.5", full)
            self.assertIn("Cached EBITDA", full)
            self.assertEqual(full.count("Shared Title"), 1)
            self.assertIn("99", full)
            self.assertNotIn(EM_DASH, full)
            self.assertIn("Shared Title", shown)

    def test_sample_sheet_header_is_not_repeated_in_search_text(self) -> None:
        _count, _summary, full = indexer.parse_file(
            SAMPLE / "02_Financial" / "2026_Financial_Model.xlsx", "02_Financial", deep=True
        )
        self.assertEqual(full.count("FY2026 Financial Model Overview"), 1)
        self.assertEqual(_count, "2 sheets")

    def _tmpdir(self):
        import tempfile
        return tempfile.TemporaryDirectory()


class RichParserTests(unittest.TestCase):
    def test_openpyxl_comments_named_ranges_and_structure(self) -> None:
        openpyxl = indexer._load_optional("openpyxl")
        self.assertIsNotNone(openpyxl, "install requirements-full.txt")
        from openpyxl.comments import Comment
        from openpyxl.workbook.defined_name import DefinedName

        with self._tmpdir() as tmp:
            path = Path(tmp) / "rich.xlsx"
            wb = openpyxl.Workbook()
            sheet = wb.active
            sheet.title = "Cover"
            sheet["A1"] = "Model Header"
            sheet["A2"] = 12345.5
            sheet["A2"].comment = Comment("Check the units", "Analyst")
            wb.defined_names.add(DefinedName(name="Revenue", attr_text="Cover!$A$2"))
            twin = wb.create_sheet("Twin")
            twin["A1"] = "Model Header"
            twin["A2"] = 99
            wb.save(path)
            count, summary, full = indexer.parse_file(path, "02_Financial", deep=True)
            self.assertEqual(count, "2 sheets")
            self.assertIn("Model Header", summary)
            self.assertEqual(full.lower().count("model header"), 1)
            self.assertIn("12345.5", full)
            self.assertIn("99", full)
            self.assertIn("Check the units", full)
            self.assertIn("Named range: Revenue", full)
            self.assertIn("Structure:", full)

    def test_docx_headers_tables_and_stdlib_fallback(self) -> None:
        docx = indexer._load_optional("docx")
        self.assertIsNotNone(docx, "install requirements-full.txt")
        with self._tmpdir() as tmp:
            path = Path(tmp) / "note.docx"
            document = docx.Document()
            document.sections[0].header.paragraphs[0].text = "HEADER MARKER"
            document.sections[0].footer.paragraphs[0].text = "FOOTER MARKER"
            document.add_paragraph("Body paragraph alpha")
            table = document.add_table(rows=1, cols=2)
            table.cell(0, 0).text = "CellLeft"
            table.cell(0, 1).text = "CellRight"
            document.save(path)
            count, summary, full = indexer.parse_file(path, "01_Corporate", deep=True)
            self.assertIn("paragraph", count)
            self.assertIn("Body paragraph alpha", summary)
            self.assertIn("HEADER MARKER", full)
            self.assertIn("FOOTER MARKER", full)
            self.assertIn("CellLeft", full)
            self.assertIn("CellRight", full)

            real = indexer._load_optional
            def hidden(name: str):
                if name == "docx":
                    return None
                return real(name)
            indexer._load_optional = hidden
            try:
                count2, summary2, full2 = indexer.parse_file(path, "01_Corporate", deep=True)
            finally:
                indexer._load_optional = real
            self.assertIn("paragraph", count2)
            self.assertIn("Body paragraph alpha", summary2)
            self.assertIn("Body paragraph alpha", full2)
            self.assertNotIn("HEADER MARKER", full2)

    def test_pdf_tables_and_pypdf_fallback(self) -> None:
        self.assertTrue(TABLE_PDF.is_file())
        count, _summary, full = indexer.parse_file(TABLE_PDF, "99_Misc", deep=True)
        self.assertEqual(count, "1 page")
        self.assertIn("AlphaRevenue", full)
        self.assertIn("BetaCost", full)
        self.assertIn("1000", full)
        self.assertIn("AlphaRevenue | BetaCost", full)

        real = indexer._load_optional
        def hidden(name: str):
            if name in {"pdfplumber", "openpyxl", "docx"}:
                return None
            return real(name)
        indexer._load_optional = hidden
        try:
            count2, summary2, full2 = indexer.parse_file(TABLE_PDF, "99_Misc", deep=True)
            board = indexer.parse_file(SAMPLE / "01_Corporate" / "Board_Minutes_DRAFT.pdf", "01_Corporate", deep=False)
            model = indexer.parse_file(SAMPLE / "02_Financial" / "2026_Financial_Model.xlsx", "02_Financial", deep=True)
            doc = indexer.parse_file(SAMPLE / "01_Corporate" / "TermSheet_Confidential_v2.docx", "01_Corporate", deep=True)
        finally:
            indexer._load_optional = real
        self.assertEqual(count2, "1 page")
        self.assertIn("AlphaRevenue", full2)
        self.assertNotIn("|", full2)
        self.assertEqual(board[0], "3 pages")
        self.assertEqual(board[1], "Board Minutes Q1 2026")
        self.assertEqual(model[0], "2 sheets")
        self.assertIn("FY2026 Financial Model Overview", model[1])
        self.assertEqual(model[2].count("FY2026 Financial Model Overview"), 1)
        self.assertIn("Confidential Term Sheet", doc[1])
        self.assertIn("discussion", doc[2])

    def _tmpdir(self):
        import tempfile
        return tempfile.TemporaryDirectory()


class ExportTests(unittest.TestCase):
    def test_docx_and_pptx_are_valid_nonempty_reports(self) -> None:
        with self._tmpdir() as tmp:
            out = Path(tmp) / "out"
            code = indexer.run_indexer(SAMPLE, out, deep=True, export_docx="", export_pptx="")
            self.assertEqual(code, 0)
            docx = out / "dd_readiness.docx"
            pptx = out / "dd_readiness.pptx"
            self.assertGreater(docx.stat().st_size, 1000)
            self.assertGreater(pptx.stat().st_size, 1000)
            self.assertTrue(zipfile.is_zipfile(docx))
            self.assertTrue(zipfile.is_zipfile(pptx))
            with zipfile.ZipFile(docx) as zf:
                self.assertIn("word/document.xml", zf.namelist())
            with zipfile.ZipFile(pptx) as zf:
                slides = [n for n in zf.namelist() if n.startswith("ppt/slides/slide")]
                self.assertGreaterEqual(len(slides), 4)
            doc_text = _xml_blob(docx, "word/")
            ppt_text = _xml_blob(pptx, "ppt/slides/")
            for blob in (doc_text, ppt_text):
                self.assertIn("Due Diligence Readiness Summary", blob)
                self.assertIn("DD Readiness Scorecard", blob)
                self.assertIn("Legal", blob)
                self.assertIn("PRESENT", blob)
                self.assertIn("Filename convention fails", blob)
                self.assertIn("Scanned / no-text PDFs", blob)
                self.assertIn("Restricted term hits", blob)
                self.assertIn("Board_Minutes_DRAFT.pdf", blob)
                self.assertIn("scan_only_blank.pdf", blob)
                self.assertNotIn(EM_DASH, blob)
            html = (out / "index.html").read_text(encoding="utf-8")
            self.assertIn("3 pages", html)
            self.assertIn("2 sheets", html)
            self.assertIn("4 slides", html)
            self.assertIn("1 sheet / 10 rows", html)
            self.assertIn("Scanned / No Text", html)
            self.assertNotIn(EM_DASH, html)

    def test_missing_export_dependency_is_a_clear_error(self) -> None:
        real = indexer._load_optional
        def hidden(name: str):
            if name in {"docx", "pptx"}:
                return None
            return real(name)
        indexer._load_optional = hidden
        try:
            with self._tmpdir() as tmp:
                out = Path(tmp) / "out"
                buf = io.StringIO()
                with redirect_stderr(buf):
                    code = indexer.run_indexer(SAMPLE, out, export_docx="", export_pptx="")
                message = buf.getvalue()
                self.assertEqual(code, 2)
                self.assertIn("python-docx is not installed", message)
                self.assertIn("python-pptx is not installed", message)
                self.assertIn("requirements-full.txt", message)
                self.assertTrue((out / "index.html").is_file())
        finally:
            indexer._load_optional = real

    def _tmpdir(self):
        import tempfile
        return tempfile.TemporaryDirectory()


class SampleRoomTests(unittest.TestCase):
    def test_existing_counts_gaps_and_filename_audit(self) -> None:
        with self._tmpdir() as tmp:
            out = Path(tmp) / "out"
            self.assertEqual(indexer.run_indexer(SAMPLE, out, deep=False, dd_preset="basic"), 0)
            html = (out / "index.html").read_text(encoding="utf-8")
            gaps = (out / "dd_gap_checklist.txt").read_text(encoding="utf-8")
            names = (out / "filename_report.txt").read_text(encoding="utf-8")
            self.assertIn("3 pages", html)
            self.assertIn("2 sheets", html)
            self.assertIn("4 slides", html)
            self.assertIn("1 sheet / 10 rows", html)
            self.assertIn("Unreadable / Encrypted", html)
            self.assertIn("N/A (legacy .xls)", html)
            self.assertIn("Legal: MISSING", gaps)
            self.assertIn("ESG: MISSING", gaps)
            self.assertIn("FAIL [draft]: 01_Corporate/Board_Minutes_DRAFT.pdf", names)
            self.assertIn("FAIL [confidential]: 01_Corporate/TermSheet_Confidential_v2.docx", names)
            self.assertIn("FAIL [NDA]: 01_Corporate/Signed_NDA_2026.pdf", names)
            self.assertIn("PASS: 02_Financial/2026_Financial_Model.xlsx", names)
            self.assertFalse((out / "search_index.js").exists())
            self.assertIn("FY2026 Financial Model Overview", html)
            self.assertIn("Board Minutes Q1 2026", html)
            deep = Path(tmp) / "deep"
            self.assertEqual(indexer.run_indexer(SAMPLE, deep, deep=True, dd_preset="basic"), 0)
            deep_html = (deep / "index.html").read_text(encoding="utf-8")
            deep_gaps = (deep / "dd_gap_checklist.txt").read_text(encoding="utf-8")
            search = (deep / "search_index.js").read_text(encoding="utf-8")
            self.assertIn("Search inside documents", deep_html)
            self.assertIn("Legal: PRESENT", deep_gaps)
            self.assertIn("Content", deep_gaps)
            self.assertIn("ESG: PRESENT", deep_gaps)
            self.assertIn("Scanned / No Text", deep_html)
            self.assertEqual(search.count("FY2026 Financial Model Overview"), 1)

    def _tmpdir(self):
        import tempfile
        return tempfile.TemporaryDirectory()


class UploadFlowTests(unittest.TestCase):
    def test_drag_drop_upload_scan_and_session_reset(self) -> None:
        self.assertIn('id="dropzone"', app.APP_HTML)
        self.assertIn("webkitdirectory", app.APP_HTML)
        self.assertIn("/api/upload", app.APP_HTML)
        app.STATE.update(status="idle", done=0, total=0, current="", error=None, out_dir=None, input_dir=None)
        port = app.pick_port(8945)
        server = app.ThreadingHTTPServer(("127.0.0.1", port), app.Handler)
        app.SERVER = server
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{port}"
        try:
            csv_bytes = b"Name,Amount\r\nAlpha,10\r\n"
            first = _multipart([
                ("02_Financial/Alpha_Accounts.csv", "Alpha_Accounts.csv", csv_bytes),
                ("../secret.csv", "secret.csv", b"Name\r\nnope\r\n"),
                ("notes.txt", "notes.txt", b"ignore me"),
                (".hidden/skip.csv", "skip.csv", b"Name\r\nx\r\n"),
            ])
            staged = self._post_upload(base, *first)
            self.assertGreaterEqual(staged["files"], 1)
            self.assertGreaterEqual(staged["skipped"], 1)
            session = Path(staged["input_dir"])
            stored = session / "02_Financial" / "Alpha_Accounts.csv"
            self.assertTrue(stored.is_file())
            self.assertEqual(stored.read_bytes(), csv_bytes)
            self.assertFalse((session / "notes.txt").exists())
            self.assertFalse((session.parent / "secret.csv").exists())
            self.assertFalse(any(path.name == "secret.csv" for path in session.rglob("*")))

            import tempfile
            out = Path(tempfile.mkdtemp(prefix="dataroom_scan_"))
            self._post_json(base + "/api/scan", {
                "input_dir": str(session),
                "out_dir": str(out),
                "deep": False,
                "restricted_terms": "confidential,privileged,draft,internal,NDA",
            })
            status = self._wait_done(base)
            self.assertEqual(status["status"], "done", status)
            report = self._get(base + "/view/index.html")
            self.assertIn("Alpha Accounts", report)
            self.assertIn("02_Financial", report)

            exported = self._post_json(base + "/api/export", {"format": "both"})
            self.assertIn("dd_readiness.docx", exported["files"])
            self.assertIn("dd_readiness.pptx", exported["files"])
            docx = self._get_bytes(base + "/view/dd_readiness.docx")
            pptx = self._get_bytes(base + "/view/dd_readiness.pptx")
            self.assertTrue(zipfile.is_zipfile(io.BytesIO(docx)))
            self.assertTrue(zipfile.is_zipfile(io.BytesIO(pptx)))
            self.assertGreater(len(docx), 1000)
            self.assertGreater(len(pptx), 1000)

            second = _multipart([
                ("99_Misc/Other.csv", "Other.csv", b"Col\r\n1\r\n"),
            ])
            again = self._post_upload(base, *second)
            self.assertFalse(session.exists())
            self.assertTrue((Path(again["input_dir"]) / "99_Misc" / "Other.csv").is_file())
        finally:
            server.shutdown()
            server.server_close()
            app.clear_upload_sessions()

    def test_safe_relative_rejects_traversal(self) -> None:
        self.assertEqual(app.safe_relative("../secret.csv")[0], None)
        self.assertEqual(app.safe_relative("..\\secret.csv")[0], None)
        self.assertEqual(app.safe_relative("folder/../../x.csv")[0], None)
        nested, reason = app.safe_relative("02_Financial/Alpha_Accounts.csv")
        self.assertEqual(reason, "")
        self.assertEqual(nested.as_posix(), "02_Financial/Alpha_Accounts.csv")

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

    def _get_bytes(self, url: str) -> bytes:
        with urllib.request.urlopen(url, timeout=30) as response:
            return response.read()

    def _wait_done(self, base: str) -> dict:
        import time
        last = {}
        for _ in range(50):
            with urllib.request.urlopen(base + "/api/status", timeout=10) as response:
                last = json.loads(response.read().decode())
            if last.get("status") in {"done", "error"}:
                return last
            time.sleep(0.1)
        return last


class WindowsScriptTests(unittest.TestCase):
    def test_bat_files_are_crlf_and_fall_back_to_py_launcher(self) -> None:
        bats = sorted(ROOT.glob("*.bat"))
        self.assertGreaterEqual(len(bats), 2)
        for path in bats:
            data = path.read_bytes()
            self.assertIn(b"\r\n", data, path.name)
            self.assertNotIn(b"\n", data.replace(b"\r\n", b""), path.name)
            text = data.decode("ascii")
            self.assertIn("where python", text)
            self.assertIn("where py", text)
            self.assertIn("py -3", text)
            self.assertNotIn(EM_DASH, text)

    def test_installer_has_no_update_url(self) -> None:
        text = (ROOT / "installer" / "DataRoomIndexer.iss").read_text(encoding="ascii")
        lowered = text.lower()
        self.assertNotIn("http://", lowered)
        self.assertNotIn("https://", lowered)
        self.assertNotIn("appupdatesurl", lowered)
        self.assertIn("3.4.1", text)
        data = (ROOT / "installer" / "DataRoomIndexer.iss").read_bytes()
        self.assertNotIn(b"\n", data.replace(b"\r\n", b""))

    def test_dashboard_sidebar_stays_available_in_a_narrow_frame(self) -> None:
        html = indexer._DASHBOARD_HTML
        self.assertNotIn("@media (max-width:960px)", html)
        self.assertIn("@media (max-width:700px)", html)
        screen, _print_marker, _rest = html.partition("@media print")
        self.assertNotIn(".side{display:none}", screen.replace(" ", ""))
        self.assertIn("overflow-x:auto", screen)
        self.assertIn("Export DOCX", html)
        self.assertIn("Export PPTX", html)

    def test_sources_have_no_em_dash_or_runtime_network_client(self) -> None:
        banned_calls = ("urllib.request.urlopen", "requests.get", "httpx.", "socket.create_connection")
        for path in [ROOT / "indexer.py", ROOT / "taxonomy.py", ROOT / "redaction.py", ROOT / "watermark.py", ROOT / "vdr.py", ROOT / "app.py", ROOT / "launcher.py", ROOT / "README.md", ROOT / "CHANGELOG.md",
                     ROOT / "requirements.txt", ROOT / "requirements-full.txt", ROOT / "dataroom_indexer.spec",
                     ROOT / "build_windows_exe.bat", ROOT / "build_windows_installer.bat",
                     ROOT / "installer" / "DataRoomIndexer.iss"]:
            text = path.read_text(encoding="utf-8")
            self.assertNotIn(EM_DASH, text, path.name)
            if path.suffix == ".py":
                for call in banned_calls:
                    self.assertNotIn(call, text, path.name)
        spec = (ROOT / "dataroom_indexer.spec").read_text(encoding="utf-8")
        for name in ("openpyxl", "docx", "pdfplumber", "pptx", "pymupdf", "fitz", "pytesseract", "pypdf", "redaction", "watermark", "vdr", "vendor"):
            self.assertIn(name, spec)


if __name__ == "__main__":
    unittest.main()
