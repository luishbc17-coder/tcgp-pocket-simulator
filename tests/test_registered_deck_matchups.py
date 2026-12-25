import unittest
from tools.registered_deck_matchups import run_registered_matchups


class RegisteredDeckMatchupTests(unittest.TestCase):
    def test_rejects_missing_gameplay(self):
        with self.assertRaises(ValueError):
            run_registered_matchups([], limit=2)

    def test_rejects_invalid_game_count(self):
        with self.assertRaises(ValueError):
            run_registered_matchups([{"id": "irrelevant"}], games=0)

    def test_unsupported_decks_never_play(self):
        result = run_registered_matchups([{"id": "irrelevant"}], limit=2, games=2)
        self.assertEqual(len(result["matchups"]), 2)
        self.assertTrue(all(m["status"] == "blocked_by_engine_validation"
                            for m in result["matchups"]))
        self.assertFalse(result["experimental_ai_evaluated"])


if __name__ == "__main__":
    unittest.main()
