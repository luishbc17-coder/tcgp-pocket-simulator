import unittest
from tools.registered_deck_compilation import audit_registered_decks


class RegisteredDeckCompilationTests(unittest.TestCase):
    def test_requires_real_gameplay_snapshot(self):
        with self.assertRaisesRegex(ValueError, "nonempty"):
            audit_registered_decks([])

    def test_missing_cards_block_every_matchup(self):
        result = audit_registered_decks([{"id": "irrelevant"}], limit=3)
        self.assertEqual(len(result["matchups"]), 3)
        self.assertTrue(all(not d["eligible"] for d in result["decks"].values()))
        self.assertTrue(all(m["status"] == "blocked_by_engine_validation"
                            for m in result["matchups"]))
        self.assertEqual(result["games_played"], 0)


if __name__ == "__main__":
    unittest.main()
