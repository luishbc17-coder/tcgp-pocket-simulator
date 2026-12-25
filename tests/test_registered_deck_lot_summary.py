import unittest
from tools.registered_deck_lot_summary import summarize_lot


class RegisteredDeckLotSummaryTests(unittest.TestCase):
    def test_no_unsupported_promotion(self):
        report = summarize_lot({"matchups": [{"left": "a", "right": "b"}]})
        self.assertEqual(report["planned_matchups"], 1)
        self.assertEqual(report["completed_technical_matchups"], 0)
        self.assertFalse(report["promote_to_default_ai"])
        self.assertFalse(report["competitive_gain_proven"])

    def test_rejects_false_experimental_claim(self):
        with self.assertRaises(ValueError):
            summarize_lot({"matchups": []}, matchups={
                "matchups": [], "experimental_ai_evaluated": True})

    def test_reports_technical_counts_without_promotion(self):
        report = summarize_lot(
            {"matchups": [{}]},
            compilation={"matchups": [{"status": "eligible_for_technical_simulation"}]},
            matchups={"matchups": [{"status": "completed_technical_comparison"}]},
            stability={"evaluated": 1, "experimental_ai_evaluated": False})
        self.assertEqual(report["engine_eligible_matchups"], 1)
        self.assertEqual(report["completed_technical_matchups"], 1)
        self.assertEqual(report["seed_stability_evaluated"], 1)
        self.assertFalse(report["promote_to_default_ai"])


if __name__ == "__main__":
    unittest.main()
