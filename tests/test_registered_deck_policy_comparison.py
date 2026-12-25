import unittest
from tools.registered_deck_policy_comparison import run_policy_comparison


class RegisteredDeckPolicyComparisonTests(unittest.TestCase):
    def test_requires_catalog(self):
        with self.assertRaises(ValueError):
            run_policy_comparison([])

    def test_blocked_decks_not_simulated(self):
        report = run_policy_comparison([{"id": "irrelevant"}], limit=2, games=2)
        self.assertEqual(len(report["matchups"]), 2)
        self.assertTrue(all(m["status"] == "blocked_by_engine_validation"
                            for m in report["matchups"]))
        self.assertFalse(report["promote_to_default_ai"])


if __name__ == "__main__":
    unittest.main()
