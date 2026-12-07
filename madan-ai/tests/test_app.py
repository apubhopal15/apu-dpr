"""Regression and API tests for the local Madan AI application."""
import importlib.util
import json
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError

APP_PATH = Path(__file__).resolve().parents[1] / "app.py"
SPEC = importlib.util.spec_from_file_location("madan_ai_app", APP_PATH)
APP = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(APP)


class AnalyseTests(unittest.TestCase):
    def test_preserves_verbatim_original(self):
        source = "  AHU air flow is 9000 CFM.  "
        result = APP.analyse(source)
        self.assertEqual(result["original"], source)

    def test_safe_wording_rules(self):
        result = APP.analyse("AHU air flow is 9000 C F M. Work is going on.")
        self.assertIn("airflow", result["corrected"])
        self.assertIn("CFM", result["corrected"])
        self.assertIn("work is in progress", result["corrected"])

    def test_detects_multiple_mep_terms(self):
        result = APP.analyse("Check AHU, VAV, BMS, HT panel, STP and HDPE pipe.")
        detected = {item["term"] for item in result["technical_terms"]}
        self.assertTrue({"AHU", "VAV", "BMS", "HT", "STP", "HDPE"}.issubset(detected))

    def test_flow_unit_is_recognized(self):
        result = APP.analyse("Pump flow is 120 m3/h.")
        self.assertIn("m³/h", {item["term"] for item in result["technical_terms"]})

    def test_personal_workspace_disables_apu_glossary(self):
        result = APP.analyse("Check AHU and VAV.", workspace="personal")
        self.assertEqual(result["technical_terms"], [])
        self.assertEqual(result["workspace"], "personal")

    def test_engineering_verification_is_never_claimed(self):
        result = APP.analyse("HT panel work is pending.")
        self.assertEqual(result["engineering_verification"], "not_performed")
        self.assertIn("not engineering approval", result["warning"])

    def test_unknown_terms_are_not_guessed(self):
        result = APP.analyse("Check unusual phrase xyzabc.")
        self.assertEqual(result["technical_terms"], [])
        self.assertTrue(any("No glossary match" in item for item in result["explanations"]))

    def test_rejects_empty_or_oversized_input(self):
        with self.assertRaises(ValueError):
            APP.analyse("   ")
        with self.assertRaises(ValueError):
            APP.analyse("x" * (APP.MAX_TEXT_CHARS + 1))


class DprDraftTests(unittest.TestCase):
    def test_builds_dpr_without_submitting(self):
        result = APP.make_dpr_draft({
            "name": "M. M. Tiwari",
            "date": "2026-12-08",
            "area": "CSS Building",
            "today_work": "HT panel cable termination in progress",
            "manpower": "4 electricians",
        })
        self.assertIn("DAILY PROGRESS REPORT (MEP)", result["draft"])
        self.assertIn("CSS Building", result["draft"])
        self.assertIn("MATERIAL REQUIRED:", result["draft"])
        self.assertFalse(result["saved"])
        self.assertFalse(result["submitted"])

    def test_missing_values_are_explicit_not_invented(self):
        result = APP.make_dpr_draft({"area": "OWC"})
        self.assertIn("Not provided", result["draft"])
        self.assertEqual(result["fields"]["today_work"], "")

    def test_rejects_non_text_and_oversized_field(self):
        with self.assertRaises(ValueError):
            APP.make_dpr_draft({"area": ["CSS"]})
        with self.assertRaises(ValueError):
            APP.make_dpr_draft({"remarks": "x" * 4001})


class HttpApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), APP.Handler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)

    def request_json(self, path, payload=None):
        if payload is None:
            request = Request(self.base + path)
        else:
            request = Request(self.base + path, data=json.dumps(payload).encode("utf-8"),
                              headers={"Content-Type": "application/json"}, method="POST")
        with urlopen(request, timeout=3) as response:
            return response.status, json.loads(response.read().decode("utf-8"))

    def test_health_and_config(self):
        status, health = self.request_json("/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(health["status"], "ok")
        _, config = self.request_json("/api/config")
        self.assertIn("dpr_draft", config["features"])
        self.assertFalse(config["persistence"])

    def test_analyse_endpoint(self):
        status, result = self.request_json("/api/analyse", {"text": "AHU air flow", "workspace": "apu"})
        self.assertEqual(status, 200)
        self.assertIn("airflow", result["corrected"])

    def test_dpr_endpoint(self):
        status, result = self.request_json("/api/dpr-draft", {"area": "CSS"})
        self.assertEqual(status, 200)
        self.assertIn("CSS", result["draft"])
        self.assertFalse(result["submitted"])

    def test_invalid_json_payload_shape_rejected(self):
        request = Request(self.base + "/api/analyse", data=b"[]",
                          headers={"Content-Type": "application/json"}, method="POST")
        with self.assertRaises(HTTPError) as ctx:
            urlopen(request, timeout=3)
        self.assertEqual(ctx.exception.code, 400)


if __name__ == "__main__":
    unittest.main()
