"""Regression tests for Madan AI's conservative text analysis."""
import importlib.util
import unittest
from pathlib import Path

APP_PATH = Path(__file__).resolve().parents[1] / "app.py"
SPEC = importlib.util.spec_from_file_location("madan_ai_app", APP_PATH)
APP = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(APP)


class AnalyseTests(unittest.TestCase):
    def test_preserves_verbatim_original(self):
        source = "  AHU air flow is 9000 CFM.  "
        result = APP.analyse(source)
        self.assertEqual(result["original"], source)

    def test_suggests_safe_airflow_formatting(self):
        result = APP.analyse("AHU air flow is 9000 CFM.")
        self.assertIn("airflow", result["corrected"])
        self.assertNotEqual(result["original"], result["corrected"])

    def test_detects_mep_terms(self):
        result = APP.analyse("Check AHU, VAV and BMS.")
        detected = {item["term"] for item in result["technical_terms"]}
        self.assertTrue({"AHU", "VAV", "BMS"}.issubset(detected))

    def test_never_claims_engineering_verification(self):
        result = APP.analyse("HT panel work is pending.")
        self.assertEqual(result["engineering_verification"], "not_performed")
        self.assertIn("not engineering approval", result["warning"])

    def test_unknown_terms_are_not_guessed(self):
        result = APP.analyse("Check the unusual site phrase xyzabc.")
        self.assertEqual(result["technical_terms"], [])
        self.assertTrue(any("No glossary match" in item for item in result["explanations"]))


if __name__ == "__main__":
    unittest.main()
