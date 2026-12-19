"""Self-contained Windows bundling, Tesseract discovery, and standalone VDR quarantine."""
from __future__ import annotations

import csv
import hashlib
import json
import os
import shutil
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

import app
import indexer
import redaction
import vdr

ROOT = Path(__file__).resolve().parents[1]
EM_DASH = "\u2014"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_pdf(path: Path, text: str) -> None:
    import pymupdf
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(path))
    doc.close()


def _fake_tesseract(folder: Path, name: str = "tesseract") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    binary = folder / name
    binary.write_text("#!/bin/sh\necho tesseract 5.0.0\n", encoding="utf-8")
    binary.chmod(0o755)
    tessdata = folder / "tessdata"
    tessdata.mkdir(exist_ok=True)
    (tessdata / "eng.traineddata").write_bytes(b"fake-traineddata")
    return binary


class TesseractDiscoveryTests(unittest.TestCase):
    def setUp(self) -> None:
        self._env = {
            "DATAROOM_TESSERACT_CMD": os.environ.get("DATAROOM_TESSERACT_CMD"),
            "TESSDATA_PREFIX": os.environ.get("TESSDATA_PREFIX"),
        }
        self._which = redaction.shutil.which
        os.environ.pop("DATAROOM_TESSERACT_CMD", None)

    def tearDown(self) -> None:
        for key, value in self._env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        redaction.shutil.which = self._which
        redaction.configure_tesseract()

    def test_env_override_wins_over_bundled_and_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            override = _fake_tesseract(root / "override")
            bundled = _fake_tesseract(root / "vendor" / "tesseract")
            path_bin = _fake_tesseract(root / "pathbin")
            os.environ["DATAROOM_TESSERACT_CMD"] = str(override)
            with mock.patch.object(redaction, "_runtime_roots", return_value=[root]), mock.patch.object(
                redaction.shutil, "which", return_value=str(path_bin)
            ):
                info = redaction.find_tesseract_binary()
            self.assertEqual(Path(info["path"]), override.resolve())
            self.assertEqual(info["source"], "system")
            self.assertTrue(info["tessdata"].endswith("tessdata"))
            self.assertNotEqual(Path(info["path"]), bundled.resolve())

    def test_bundled_meipass_app_dir_and_vendor_with_tessdata(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            exe_dir = root / "app"
            meipass = root / "meipass"
            exe_dir.mkdir()
            meipass_bin = _fake_tesseract(meipass / "tesseract")
            app_bin = _fake_tesseract(exe_dir / "tesseract")
            vendor_bin = _fake_tesseract(root / "vendor" / "tesseract")
            fake_exe = exe_dir / "DataRoomIndexer.exe"
            fake_exe.write_bytes(b"exe")
            with mock.patch.object(redaction.sys, "frozen", True, create=True), mock.patch.object(
                redaction.sys, "executable", str(fake_exe)
            ), mock.patch.object(redaction.sys, "_MEIPASS", str(meipass), create=True), mock.patch.object(
                redaction, "_repo_root", return_value=root
            ), mock.patch.object(redaction.shutil, "which", return_value=None), mock.patch.object(
                redaction, "_windows_tesseract_candidates", return_value=[]
            ):
                info = redaction.find_tesseract_binary()
                configured = redaction.configure_tesseract()
            self.assertEqual(info["source"], "bundled")
            self.assertEqual(Path(info["path"]), app_bin.resolve())
            self.assertEqual(Path(configured["tessdata"]), (exe_dir / "tesseract" / "tessdata").resolve())
            self.assertEqual(os.environ.get("TESSDATA_PREFIX"), configured["tessdata"])

            app_bin.unlink()
            with mock.patch.object(redaction.sys, "frozen", True, create=True), mock.patch.object(
                redaction.sys, "executable", str(fake_exe)
            ), mock.patch.object(redaction.sys, "_MEIPASS", str(meipass), create=True), mock.patch.object(
                redaction, "_repo_root", return_value=root
            ), mock.patch.object(redaction.shutil, "which", return_value=None), mock.patch.object(
                redaction, "_windows_tesseract_candidates", return_value=[]
            ):
                info = redaction.find_tesseract_binary()
            self.assertEqual(Path(info["path"]), meipass_bin.resolve())
            self.assertEqual(info["source"], "bundled")

            meipass_bin.unlink()
            with mock.patch.object(redaction.sys, "frozen", False, create=True), mock.patch.object(
                redaction, "_repo_root", return_value=root
            ), mock.patch.object(redaction.shutil, "which", return_value=None), mock.patch.object(
                redaction, "_windows_tesseract_candidates", return_value=[]
            ):
                info = redaction.find_tesseract_binary()
            self.assertEqual(Path(info["path"]), vendor_bin.resolve())
            self.assertEqual(info["source"], "bundled")

    def test_internal_folder_and_linux_binary_name(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            exe_dir = root / "app"
            binary = _fake_tesseract(exe_dir / "_internal" / "tesseract", name="tesseract")
            fake_exe = exe_dir / "DataRoomIndexer.exe"
            exe_dir.mkdir(exist_ok=True)
            fake_exe.write_bytes(b"exe")
            with mock.patch.object(redaction.sys, "frozen", True, create=True), mock.patch.object(
                redaction.sys, "executable", str(fake_exe)
            ), mock.patch.object(redaction, "_repo_root", return_value=root / "missing-repo"), mock.patch.object(
                redaction.shutil, "which", return_value=None
            ), mock.patch.object(redaction, "_windows_tesseract_candidates", return_value=[]):
                info = redaction.find_tesseract_binary()
            self.assertEqual(Path(info["path"]), binary.resolve())
            self.assertEqual(info["source"], "bundled")

    def test_system_path_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path_bin = _fake_tesseract(root / "pathbin")
            with mock.patch.object(redaction, "_runtime_roots", return_value=[root / "empty"]), mock.patch.object(
                redaction, "_windows_tesseract_candidates", return_value=[]
            ), mock.patch.object(redaction.shutil, "which", return_value=str(path_bin)):
                info = redaction.find_tesseract_binary()
            self.assertEqual(Path(info["path"]), path_bin.resolve())
            self.assertEqual(info["source"], "system")


class StatusCapabilityTests(unittest.TestCase):
    def test_api_status_reports_pymupdf_and_tesseract_source(self) -> None:
        self.assertIn("PyMuPDF (PDF Redact/Watermark/Bates)", app.APP_HTML)
        self.assertIn("Tesseract OCR (Scanned PDFs)", app.APP_HTML)
        self.assertIn("Bundled", app.APP_HTML)
        self.assertIn("System", app.APP_HTML)
        self.assertIn("Missing", app.APP_HTML)
        app.STATE.update(status="idle", done=0, total=0, current="", error=None, out_dir=None, input_dir=None)
        port = app.pick_port(8988)
        server = app.ThreadingHTTPServer(("127.0.0.1", port), app.Handler)
        app.SERVER = server
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/status", timeout=10) as response:
                payload = json.loads(response.read().decode())
            caps = payload.get("capabilities") or {}
            pymu = caps.get("pymupdf") or {}
            tess = caps.get("tesseract") or {}
            self.assertIn(pymu.get("source"), {"bundled", "system", "missing"})
            self.assertIn(tess.get("source"), {"bundled", "system", "missing"})
            self.assertEqual(payload.get("version"), "3.4.1")
            if redaction.pymupdf_module() is not None:
                self.assertEqual(pymu.get("source"), "system")
                self.assertTrue(pymu.get("available"))
        finally:
            server.shutdown()
            server.server_close()

    def test_status_marks_missing_tesseract(self) -> None:
        with mock.patch.object(redaction, "find_tesseract_binary", return_value={
            "path": "", "source": "missing", "tessdata": "", "label": "Missing",
        }), mock.patch.object(redaction, "tesseract_available", return_value=False):
            caps = redaction.capability_status()
        self.assertEqual(caps["tesseract"]["source"], "missing")
        self.assertEqual(caps["tesseract"]["label"], "Missing")


class StandaloneVdrQuarantineTests(unittest.TestCase):
    def test_standalone_normalize_vdr_quarantines_xls_and_corrupt_pdf(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            room = root / "room"
            good = room / "01_Corporate" / "Board_Minutes.pdf"
            xls = room / "02_Financial" / "Legacy_Tax_Register.xls"
            corrupt = room / "99_Misc" / "corrupt_document.pdf"
            _write_pdf(good, "Board minutes for the data room")
            xls.parent.mkdir(parents=True, exist_ok=True)
            xls.write_bytes(b"legacy-xls-placeholder")
            corrupt.parent.mkdir(parents=True, exist_ok=True)
            corrupt.write_bytes(b"%PDF-1.4 this is not a valid pdf")
            originals = {path: _sha256(path) for path in (good, xls, corrupt)}
            out = root / "out"
            code = indexer.run_indexer(room, out, normalize_vdr=True)
            self.assertEqual(code, 0)
            for path, digest in originals.items():
                self.assertEqual(_sha256(path), digest)
            vdr_root = out / "investor_vdr"
            names = [path.name.lower() for path in vdr_root.rglob("*") if path.is_file()]
            self.assertTrue(any(name.endswith(".pdf") and "board" in name for name in names))
            self.assertFalse(any(name.endswith(".xls") for name in names))
            self.assertFalse(any("corrupt" in name for name in names))
            mapping_path = out / "vdr_path_mapping.csv"
            with mapping_path.open(encoding="utf-8") as handle:
                rows = {row["Original Path"]: row for row in csv.DictReader(handle)}
            self.assertTrue(rows["01_Corporate/Board_Minutes.pdf"]["Normalized VDR Path"])
            self.assertFalse(rows["02_Financial/Legacy_Tax_Register.xls"]["Normalized VDR Path"])
            self.assertFalse(rows["99_Misc/corrupt_document.pdf"]["Normalized VDR Path"])
            self.assertEqual(rows["02_Financial/Legacy_Tax_Register.xls"]["Redaction Status"], "QUARANTINED")
            self.assertEqual(rows["99_Misc/corrupt_document.pdf"]["Redaction Status"], "QUARANTINED")
            self.assertIn("legacy", (rows["02_Financial/Legacy_Tax_Register.xls"]["Notes"] or "").lower())
            self.assertTrue(vdr.standalone_quarantine_reason({
                "rel": "02_Financial/Legacy_Tax_Register.xls", "ftype": "XLS", "count": "N/A (legacy .xls)",
            }))
            self.assertTrue(vdr.standalone_quarantine_reason({
                "rel": "99_Misc/corrupt_document.pdf", "ftype": "PDF", "count": "Unreadable / Encrypted",
            }))
            self.assertFalse(vdr.standalone_quarantine_reason({
                "rel": "01_Corporate/Board_Minutes.pdf", "ftype": "PDF", "count": "1 page",
            }))


class PackagingAndDocsTests(unittest.TestCase):
    def test_windows_build_scripts_bundle_full_extras_and_tesseract(self) -> None:
        exe = (ROOT / "build_windows_exe.bat").read_text(encoding="ascii")
        installer = (ROOT / "build_windows_installer.bat").read_text(encoding="ascii")
        spec = (ROOT / "dataroom_indexer.spec").read_text(encoding="utf-8")
        iss = (ROOT / "installer" / "DataRoomIndexer.iss").read_text(encoding="ascii")
        for text in (exe, installer):
            self.assertIn("requirements-full.txt", text)
            self.assertNotIn("pip install -r requirements.txt", text)
            self.assertIn("--skip-tesseract", text)
            self.assertIn(r"vendor\tesseract", text)
        self.assertIn("collect_all", spec)
        self.assertIn("fitz", spec)
        self.assertIn("pymupdf", spec)
        self.assertIn("vendor", spec)
        self.assertIn("tesseract", spec)
        self.assertIn(r"{app}\tesseract", iss)
        self.assertIn("3.4.1", iss)
        self.assertEqual(indexer.APP_VERSION, "3.4.1")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("Version 3.4.1", readme)
        self.assertIn("AGPL-3.0", readme)
        self.assertIn("vendor\\tesseract", readme)

    def test_zero_em_dashes_across_sources_scripts_and_docs(self) -> None:
        paths = [
            ROOT / "indexer.py", ROOT / "taxonomy.py", ROOT / "redaction.py", ROOT / "watermark.py",
            ROOT / "vdr.py", ROOT / "app.py", ROOT / "launcher.py", ROOT / "README.md",
            ROOT / "CHANGELOG.md", ROOT / "dataroom_indexer.spec", ROOT / "build_windows_exe.bat",
            ROOT / "build_windows_installer.bat", ROOT / "installer" / "DataRoomIndexer.iss",
            ROOT / "requirements.txt", ROOT / "requirements-full.txt",
            ROOT / "tests" / "test_v341.py", ROOT / "tests" / "test_v340.py",
            ROOT / "tests" / "test_roadmap.py", ROOT / "tests" / "test_redaction.py",
        ]
        for path in paths:
            text = path.read_text(encoding="utf-8")
            self.assertNotIn(EM_DASH, text, path.name)


if __name__ == "__main__":
    unittest.main()
