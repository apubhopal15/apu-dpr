import unittest

from drive_search import search

class DriveSearchTests(unittest.TestCase):
    def setUp(self):
        self.index = {
            "files": [
                {"id":"1","name":"CSS HT Panel GA Drawing.pdf","relativePath":"APU/CSS/Drawings/CSS HT Panel GA Drawing.pdf","mimeType":"application/pdf","webViewLink":"https://drive.google.com/file/d/1/view"},
                {"id":"2","name":"BOQ HVAC.xlsx","relativePath":"APU/BOQ/BOQ HVAC.xlsx","mimeType":"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"},
                {"id":"3","name":"Vendor Offer.pdf","relativePath":"APU/Vendor/Vendor Offer.pdf","mimeType":"application/pdf"},
            ]
        }

    def test_filename_and_folder_terms_rank(self):
        hits = search(self.index, "CSS HT Panel")
        self.assertEqual(hits[0]["fileId"], "1")

    def test_no_match(self):
        self.assertEqual(search(self.index, "nonexistent drawing"), [])

    def test_empty_query(self):
        self.assertEqual(search(self.index, "   "), [])

    def test_link_is_returned_for_navigation(self):
        hits = search(self.index, "CSS")
        self.assertEqual(hits[0]["webViewLink"], "https://drive.google.com/file/d/1/view")

if __name__ == "__main__":
    unittest.main()
