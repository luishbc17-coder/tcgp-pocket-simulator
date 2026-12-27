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


    def test_equal_totals_can_hide_reversals(self):
        from tools.registered_deck_policy_comparison import paired
        a = {10: ("left", []), 11: ("right", [])}
        b = {10: ("draw", ["move"]), 11: ("left", [])}
        result = paired(a, b, 2, 10)
        self.assertEqual(result["delta"], 0)
        self.assertEqual(result["gains"], [11])
        self.assertEqual(result["losses"], [10])
        self.assertEqual(result["lost_examples"][0]["decisions"], ["move"])
        self.assertIsNone(result["approximate_ci95"])

    def test_mismatched_seeds_fail(self):
        from tools.registered_deck_policy_comparison import paired
        with self.assertRaises(ValueError):
            paired({1: ("left", [])}, {2: ("left", [])}, 1, 1)

    def test_ties_and_isolated_penalties(self):
        from tools.registered_deck_policy_comparison import select_action
        from tactical_mobility_experiment import MobilityCandidate as C
        stay = C("stay", True, 0, 0, 0)
        for move, penalties in [(C("retreat:0", True, .4, .5, 0), (.15, 0)),
                                (C("retreat:0", True, 0, .5, 1), (0, .15))]:
            self.assertEqual(select_action([stay, move], 0, 0), move)
            self.assertEqual(select_action([stay, move], *penalties), stay)
        self.assertEqual(select_action([C("retreat:0", True, 0, 0, 0), stay], 0, 0), stay)


if __name__ == "__main__":
    unittest.main()
