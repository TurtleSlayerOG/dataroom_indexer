"""v3.5.0 multi-sector DD taxonomy packs, catalog API, and classification."""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

import app
import indexer
import taxonomy
import vdr

ROOT = Path(__file__).resolve().parents[1]
EM_DASH = "\u2014"
SECTION_ID_RE = re.compile(r"^\d{2}$")
EXPECTED_PRESETS = [
    "mining",
    "general",
    "basic",
    "saas",
    "real_estate",
    "energy",
    "healthcare",
    "financial_services",
    "manufacturing",
    "retail",
    "construction",
    "agriculture",
    "vc_startup",
    "oil_gas",
    "hospitality",
    "logistics",
    "media",
]
SAMPLE_CLASSIFICATIONS = [
    ("saas", "SOC_2_Type_II_Report.pdf", "SOC 2 Type II report covering security controls.", "07 Security, SOC 2, ISO 27001 & Pen Tests"),
    ("real_estate", "Rent_Roll_Q4.xlsx", "Current rent roll with tenant, passing rent, and WALE.", "03 Rent Roll & Tenant Leases"),
    ("energy", "Power_Purchase_Agreement_PPA.pdf", "Power purchase agreement and offtake volumes.", "06 Power Purchase Agreements & Offtake"),
    ("healthcare", "Clinical_Trial_Protocol_Phase_III.pdf", "Clinical trial protocol for the phase III study.", "03 Clinical Trials & R&D"),
    ("financial_services", "AFSL_Compliance_Manual.pdf", "AFSL compliance manual and licence conditions.", "03 Regulatory Licensing AFSL, FCA & SEC"),
    ("construction", "WIP_Schedule_FY26.xlsx", "WIP schedule and work in progress by project.", "02 Financials & WIP Schedules"),
    ("agriculture", "Water_Allocation_License.pdf", "Water allocation license and seasonal entitlement.", "04 Water Rights, Licenses & Allocations"),
    ("vc_startup", "SAFE_Note_Series_Seed.pdf", "SAFE note for the seed round and cap table impact.", "02 Cap Table, SAFE, Convertible Notes & Corporate"),
    ("oil_gas", "SPE_PRMS_Reserves_Report.pdf", "SPE-PRMS reserves report with 1P and 2P volumes.", "04 Reserves & Resources SPE-PRMS Reports"),
    ("hospitality", "Liquor_License_Renewal.pdf", "Liquor license renewal and RSA conditions.", "04 Liquor, Gaming & Council Licenses"),
    ("manufacturing", "Bill_of_Materials_BOM.xlsx", "BOM and standard costing for the current SKU family.", "02 Financials, Costing & BOM"),
    ("retail", "SKU_Margin_Report.xlsx", "SKU margins and like for like sales by store.", "02 Financials & SKU Margins"),
    ("logistics", "COR_Chain_of_Responsibility_Manual.pdf", "Chain of responsibility manual and NHVR duties.", "04 Operator Licenses, Safety & COR Compliance"),
    ("media", "ARPU_Churn_Subscriber_Report.xlsx", "Subscriber ARPU, churn, and audience analytics.", "04 Subscriber, ARPU, Churn & Audience Analytics"),
]


class PresetCatalogTests(unittest.TestCase):
    def test_all_seventeen_presets_load_with_valid_sections(self) -> None:
        self.assertEqual(taxonomy.DEFAULT_PRESET, "mining")
        self.assertEqual(taxonomy.preset_ids(), EXPECTED_PRESETS)
        self.assertEqual(len(taxonomy.PRESETS), 17)
        catalog = taxonomy.list_presets()
        self.assertEqual([item["id"] for item in catalog], EXPECTED_PRESETS)
        for preset_id in EXPECTED_PRESETS:
            preset = taxonomy.load_preset(preset_id)
            resolved = taxonomy.resolve_taxonomy(preset_id)
            self.assertEqual(preset["id"], preset_id)
            self.assertEqual(resolved["id"], preset_id)
            self.assertTrue(preset["name"])
            self.assertIn(preset["mode"], {"primary", "multi"})
            self.assertGreaterEqual(len(preset["sections"]), 5)
            ids = [section["id"] for section in preset["sections"]]
            names = [section["name"] for section in preset["sections"]]
            self.assertEqual(len(ids), len(set(ids)), preset_id)
            self.assertEqual(len(names), len(set(name.casefold() for name in names)), preset_id)
            for section in preset["sections"]:
                self.assertRegex(section["id"], SECTION_ID_RE)
                self.assertTrue(section["name"].strip())
                self.assertTrue(section["keywords"])
                self.assertLessEqual(len(section["keywords"]), taxonomy.MAX_KEYWORDS)
                if preset_id != "basic":
                    self.assertTrue(section["name"].startswith(section["id"] + " "))

    def test_legacy_presets_stay_intact(self) -> None:
        mining = taxonomy.load_preset("mining")
        general = taxonomy.load_preset("general")
        basic = taxonomy.load_preset("basic")
        self.assertEqual(len(mining["sections"]), 13)
        self.assertEqual(mining["sections"][4]["name"], "05 Tenure, Permits & Royalties")
        self.assertEqual(general["sections"][4]["name"], "05 Regulatory, Permits & Licences")
        self.assertEqual(len(basic["sections"]), 5)
        self.assertEqual(basic["mode"], "multi")
        self.assertEqual(mining["name"], "Mining & Resources")


class SectorClassificationTests(unittest.TestCase):
    def test_representative_sector_files_classify_to_expected_sections(self) -> None:
        for preset_id, filename, snippet, expected in SAMPLE_CLASSIFICATIONS:
            with self.subTest(preset=preset_id, filename=filename):
                preset = taxonomy.resolve_taxonomy(preset_id)
                classified = taxonomy.classify_document(filename, snippet, preset)
                self.assertEqual(classified["primary"], expected)

    def test_sector_presets_drive_normalize_vdr_folders(self) -> None:
        for preset_id, filename, snippet, expected in SAMPLE_CLASSIFICATIONS:
            with self.subTest(preset=preset_id, filename=filename):
                with tempfile.TemporaryDirectory() as tmp:
                    room = Path(tmp) / "room"
                    room.mkdir()
                    source = room / filename
                    if source.suffix.lower() == ".xlsx":
                        source.write_bytes(b"PK\x03\x04placeholder")
                    else:
                        source.write_text(snippet, encoding="utf-8")
                    # CSV is a supported type and keeps the test independent of PDF writers.
                    csv_name = Path(filename).stem + ".csv"
                    (room / csv_name).write_text("Item,Value\n" + snippet + ",1\n", encoding="utf-8")
                    source.unlink()
                    out = Path(tmp) / "out"
                    code = indexer.run_indexer(
                        room, out, deep=True, dd_preset=preset_id, normalize_vdr=True,
                    )
                    self.assertEqual(code, 0)
                    preset = taxonomy.load_preset(preset_id)
                    section = next(item for item in preset["sections"] if item["name"] == expected)
                    folder = vdr.section_folder_name(section["id"], section["name"])
                    vdr_root = out / "investor_vdr"
                    self.assertTrue((vdr_root / folder).is_dir(), folder)
                    names = [path.name for path in (vdr_root / folder).iterdir() if path.is_file()]
                    self.assertTrue(names, folder)
                    mapping = (out / "vdr_path_mapping.csv").read_text(encoding="utf-8")
                    self.assertIn(expected, mapping)
                    self.assertNotIn(EM_DASH, mapping)


class AppCatalogTests(unittest.TestCase):
    def test_api_dd_presets_returns_all_seventeen_with_mining_default(self) -> None:
        self.assertIn("renderPresetSelect", app.APP_HTML)
        self.assertIn("/api/dd-presets", app.APP_HTML)
        self.assertIn("Customize this preset", app.APP_HTML)
        port = app.pick_port(8991)
        server = app.ThreadingHTTPServer(("127.0.0.1", port), app.Handler)
        app.SERVER = server
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/dd-presets", timeout=10) as response:
                payload = json.loads(response.read().decode())
            self.assertEqual(payload.get("default"), "mining")
            presets = payload.get("presets") or []
            self.assertEqual(len(presets), 17)
            self.assertEqual([item["id"] for item in presets], EXPECTED_PRESETS)
            self.assertEqual(presets[0]["name"], "Mining & Resources")
            saas = next(item for item in presets if item["id"] == "saas")
            self.assertTrue(any("soc 2" in kw for section in saas["sections"] for kw in section["keywords"]))
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=10) as response:
                html = response.read().decode("utf-8")
            self.assertIn('id="ddPreset"', html)
            self.assertIn("Mining &amp; Resources", html)
            self.assertNotIn(EM_DASH, html)
        finally:
            server.shutdown()
            server.server_close()

    def test_cli_help_lists_sector_presets(self) -> None:
        parser_help = indexer.tax.preset_ids()
        self.assertEqual(parser_help, EXPECTED_PRESETS)
        self.assertIn("saas", parser_help)
        self.assertIn("media", parser_help)


class VersionAndHygieneTests(unittest.TestCase):
    def test_version_is_350_across_app_installer_and_docs(self) -> None:
        self.assertEqual(indexer.APP_VERSION, "3.5.0")
        iss = (ROOT / "installer" / "DataRoomIndexer.iss").read_text(encoding="ascii")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        workflow = (ROOT / ".github" / "workflows" / "build-windows.yml").read_text(encoding="utf-8")
        spec = (ROOT / "dataroom_indexer.spec").read_text(encoding="utf-8")
        self.assertIn("3.5.0", iss)
        self.assertIn("Version 3.5.0", readme)
        self.assertIn("## 3.5.0", changelog)
        self.assertIn("steps.app_version.outputs.version", workflow)
        self.assertIn("sector_presets", spec)
        self.assertIn("saas", readme)
        self.assertIn("oil_gas", readme)
        self.assertIn("upx=False", spec)
        self.assertIn("disable_windowed_traceback=True", spec)
        self.assertIn("DATAROOM_INDEXER_LOG", workflow)
        self.assertIn("-Method Post", workflow)
        self.assertIn("/api/dd-presets", workflow)
        self.assertIn("-lt 60", workflow)

    def test_modified_and_added_files_have_no_em_dash(self) -> None:
        paths = [
            ROOT / "taxonomy.py",
            ROOT / "sector_presets.py",
            ROOT / "indexer.py",
            ROOT / "app.py",
            ROOT / "launcher.py",
            ROOT / "dataroom_indexer.spec",
            ROOT / "installer" / "DataRoomIndexer.iss",
            ROOT / ".github" / "workflows" / "build-windows.yml",
            ROOT / "README.md",
            ROOT / "CHANGELOG.md",
            ROOT / "tests" / "test_v350.py",
            ROOT / "tests" / "test_v341.py",
            ROOT / "tests" / "test_v340.py",
            ROOT / "tests" / "test_roadmap.py",
        ]
        for path in paths:
            text = path.read_text(encoding="utf-8")
            self.assertNotIn(EM_DASH, text, path.name)


class WindowedStartupTests(unittest.TestCase):
    def test_main_survives_missing_stdout_and_stderr(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "startup.log"
            env = {"DATAROOM_INDEXER_LOG": str(log_path)}
            with mock.patch.dict(os.environ, env, clear=False), mock.patch.object(
                sys, "argv", ["app.py", "--no-browser", "--port", "18991"]
            ), mock.patch.object(sys, "stdout", None), mock.patch.object(
                sys, "stderr", None
            ), mock.patch.object(app.ThreadingHTTPServer, "serve_forever", return_value=None):
                code = app.main()
            self.assertEqual(code, 0)
            self.assertTrue(log_path.is_file())
            self.assertIn("Listening on", log_path.read_text(encoding="utf-8"))

    def test_main_writes_fatal_traceback_and_returns_nonzero(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "startup.log"
            env = {"DATAROOM_INDEXER_LOG": str(log_path)}
            with mock.patch.dict(os.environ, env, clear=False), mock.patch.object(
                sys, "argv", ["app.py", "--no-browser", "--port", "18992"]
            ), mock.patch.object(sys, "stdout", None), mock.patch.object(
                sys, "stderr", None
            ), mock.patch.object(app, "pick_port", side_effect=RuntimeError("port boom")):
                code = app.main()
            self.assertEqual(code, 1)
            text = log_path.read_text(encoding="utf-8")
            self.assertIn("Fatal startup error", text)
            self.assertIn("port boom", text)
            self.assertNotIn(EM_DASH, text)

    def test_startup_log_path_honours_env_override(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "custom.log"
            with mock.patch.dict(os.environ, {"DATAROOM_INDEXER_LOG": str(target)}, clear=False):
                self.assertEqual(app.startup_log_path(), target)


if __name__ == "__main__":
    unittest.main()
