import unittest
from tools.registered_deck_cohorts import eligible_decks, matchup_manifest


class RegisteredDeckCohortTests(unittest.TestCase):
    def test_eligible_decks_have_verified_20_card_identity(self):
        decks = eligible_decks()
        self.assertGreaterEqual(len(decks), 2)
        self.assertTrue(all(sum(d["cards"].values()) == 20 for d in decks.values()))
        self.assertTrue(all(d["release_stage"] == "technical_tested" for d in decks.values()))

    def test_manifest_is_deterministic_and_distinct(self):
        a = matchup_manifest(5)
        self.assertEqual(a, matchup_manifest(5))
        self.assertEqual(len(a["matchups"]), 5)
        for matchup in a["matchups"]:
            self.assertNotEqual(matchup["left_signature"], matchup["right_signature"])
            self.assertNotEqual(matchup["seed_development"], matchup["seed_reserved"])
            self.assertEqual(len(matchup["seat_orders"]), 2)
            self.assertEqual(matchup["status"], "awaiting_compilation_and_engine_validation")

    def test_rejects_invalid_limit(self):
        with self.assertRaises(ValueError):
            matchup_manifest(0)


if __name__ == "__main__":
    unittest.main()
