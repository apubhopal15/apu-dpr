import unittest

from ai_supervisor.pvsa_matching import resolve_pvsa_identity


class PvsaIdentityTests(unittest.TestCase):
    def setUp(self):
        self.db = {
            "R1": {"srNo": "2.1.1", "building": "External", "desc": "Pipe work", "unit": "M", "qty": 710},
            "R2": {"srNo": "2.1.1", "building": "Academic Block", "desc": "Pipe work", "unit": "M", "qty": 5990},
            "R3": {"srNo": "4.5.2", "building": "CSS", "desc": "GI flat 50x6", "unit": "KG", "qty": 1400},
            "R4": {"srNo": "4.5.2", "building": "CSS", "desc": "GI flat 25x6", "unit": "KG", "qty": 100},
        }

    def test_same_boq_number_separated_by_building(self):
        a = resolve_pvsa_identity(self.db, {"boqNo": "2.1.1", "building": "External"})
        b = resolve_pvsa_identity(self.db, {"boqNo": "2.1.1", "building": "Academic Block"})
        self.assertEqual(a[1], "R1")
        self.assertEqual(b[1], "R2")
        self.assertNotEqual(a[0], b[0])

    def test_explicit_key_selects_exact_master_row(self):
        identity, key = resolve_pvsa_identity(self.db, {"boqNo": "4.5.2", "boqKey": "R4"})
        self.assertEqual(key, "R4")
        self.assertIn("R4", identity)

    def test_ambiguous_number_is_not_assigned_to_first_candidate(self):
        identity, key = resolve_pvsa_identity(self.db, {"boqNo": "4.5.2", "building": "CSS"})
        self.assertIsNone(key)
        self.assertIn("UNMAPPED", identity)

    def test_unique_number_can_be_resolved_without_building(self):
        db = {"R1": {"srNo": "9.1.1", "building": "External", "desc": "Cable", "unit": "M"}}
        identity, key = resolve_pvsa_identity(db, {"boqNo": "9.1.1"})
        self.assertEqual(key, "R1")


if __name__ == "__main__":
    unittest.main()


class DataQualityAlertTests(unittest.TestCase):
    def test_unmapped_and_overrun_are_flagged(self):
        from ai_supervisor.pvsa_matching import build_data_quality_alerts

        alerts = build_data_quality_alerts([
            {"boqNo": "12.1.4", "building": "CSS", "boqMappingStatus": "unmapped_or_ambiguous", "desc": "Cable tray", "boqQty": 0, "balance": 0},
            {"boqNo": "9.1.1", "building": "External", "boqMappingStatus": "matched", "desc": "Pipe", "boqQty": 5200, "balance": -1400},
        ])
        self.assertEqual([a["type"] for a in alerts], ["boq_mapping_unresolved", "cumulative_quantity_overrun"])
        self.assertEqual(alerts[1]["overrunQty"], 1400)

    def test_no_alert_for_matched_quantity_within_boq(self):
        from ai_supervisor.pvsa_matching import build_data_quality_alerts

        self.assertEqual(build_data_quality_alerts([
            {"boqNo": "1.1", "boqMappingStatus": "matched", "boqQty": 100, "balance": 25}
        ]), [])
