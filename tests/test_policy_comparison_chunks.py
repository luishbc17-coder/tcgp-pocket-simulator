"""Regression checks for multi-chunk A/B crossover accounting.

Run: python -m unittest tests.test_policy_comparison_chunks
"""
import unittest
from unittest.mock import patch

from policy_comparison import run_comparison


class ChunkedCrossoverTests(unittest.TestCase):
    @patch("policy_comparison.run_technical_batch")
    def test_chunk_offsets_and_policy_mapping(self, batch):
        calls = []
        def fake(*args, **kwargs):
            calls.append((kwargs["agent_modes"], kwargs["round_offset"], kwargs["games"]))
            n = kwargs["games"]
            return {
                "completed": n, "failed": 0,
                "outcomes": {"left": n, "right": 0, "draw": 0},
                "tactical_audit": {
                    "observed_attack_decisions": n,
                    "proven_missed_immediate_wins": 0,
                },
            }
        batch.side_effect = fake
        report = run_comparison(games=1001, policies=("tactical", "planning"))
        self.assertEqual(calls, [
            (("tactical", "planning"), 0, 1000),
            (("tactical", "planning"), 1000, 1),
            (("planning", "tactical"), 0, 1000),
            (("planning", "tactical"), 1000, 1),
        ])
        pair = report["pairs"][0]
        self.assertEqual(pair["completed"], 2002)
        self.assertEqual(pair["wins"], {"tactical": 1001, "planning": 1001})
        self.assertEqual(pair["draws"], 0)
        self.assertEqual(pair["assignments"][0]["wins"]["tactical"], 1001)
        self.assertEqual(pair["assignments"][1]["wins"]["planning"], 1001)

    @patch("policy_comparison.run_technical_batch")
    def test_incomplete_batch_fails_loudly(self, batch):
        batch.return_value = {
            "completed": 1, "failed": 0, "errors": [],
            "outcomes": {"left": 0, "right": 0, "draw": 1},
            "tactical_audit": {
                "observed_attack_decisions": 0,
                "proven_missed_immediate_wins": 0,
            },
        }
        with self.assertRaises(RuntimeError):
            run_comparison(games=2, policies=("tactical", "planning"))


if __name__ == "__main__":
    unittest.main()
