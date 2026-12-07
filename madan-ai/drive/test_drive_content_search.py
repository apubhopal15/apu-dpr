import unittest
from drive_content_search import search

class DriveContentSearchTests(unittest.TestCase):
    def setUp(self):
        self.items = [
            {"fileId":"1","name":"CSS Pump BOQ.xlsx","path":"APU/CSS/CSS Pump BOQ.xlsx",
             "text":"Pump discharge pressure 7 bar and flow 120 m3/h", "status":"extracted"},
            {"fileId":"2","name":"AHU Schedule.pdf","path":"APU/HVAC/AHU Schedule.pdf",
             "text":"AHU 9000 CFM VAV system", "status":"extracted"},
        ]

    def test_searches_document_body(self):
        hits = search(self.items, "discharge pressure")
        self.assertEqual(hits[0]["name"], "CSS Pump BOQ.xlsx")

    def test_searches_name_and_path(self):
        hits = search(self.items, "CSS Pump")
        self.assertEqual(hits[0]["name"], "CSS Pump BOQ.xlsx")

    def test_empty_query(self):
        self.assertEqual(search(self.items, "   "), [])

    def test_no_match(self):
        self.assertEqual(search(self.items, "unmatched term"), [])

if __name__ == "__main__":
    unittest.main()
