import unittest
from tools.registered_deck_regression import compare_registered_matchups


def batch(wins, losses, draws=0):
    return {"configured": wins + losses + draws,
            "completed": wins + losses + draws, "failed": 0,
            "outcomes": {"left": wins, "right": losses, "draw": draws}}


class RegisteredDeckRegressionTests(unittest.TestCase):
    def test_stable_matchup(self):
        report = {"matchups": [{"left": "a", "right": "b",
            "status": "completed_technical_comparison",
            "development": batch(6, 4), "reserved": batch(5, 5)}]}
        result = compare_registered_matchups(report)
        self.assertEqual(result["evaluated"], 1)
        self.assertEqual(result["seed_sensitive"], 0)
        self.assertFalse(result["experimental_ai_evaluated"])

    def test_seed_sensitive(self):
        report = {"matchups": [{"left": "a", "right": "b",
            "status": "completed_technical_comparison",
            "development": batch(9, 1), "reserved": batch(2, 8)}]}
        self.assertEqual(compare_registered_matchups(report)["seed_sensitive"], 1)

    def test_incomplete_is_rejected(self):
        invalid = batch(3, 2)
        invalid["completed"] = 4
        report = {"matchups": [{"left": "a", "right": "b",
            "status": "completed_technical_comparison",
            "development": invalid, "reserved": batch(3, 2)}]}
        with self.assertRaises(ValueError):
            compare_registered_matchups(report)

    def test_blocked_not_evaluable(self):
        result = compare_registered_matchups({"matchups": [
            {"left": "a", "right": "b", "status": "blocked_by_engine_validation"}]})
        self.assertEqual(result["evaluated"], 0)
        self.assertEqual(result["matchups"][0]["regression_status"], "not_evaluable")


if __name__ == "__main__":
    unittest.main()
