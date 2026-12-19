import unittest
from batch_gate_adapter import batch_to_rows, screen_batches


def batch(outcomes, seed=10):
    return dict(seed=seed, completed=len(outcomes), failed=0, not_attempted=0,
                agent_modes=["strategic", "strategic"], policy_ids=["strategic","strategic"],
                round_offset=0,decks={"left":{"signature":"L"},"right":{"signature":"R"}},
                round_outcomes=outcomes)


class BatchGateAdapterTests(unittest.TestCase):
    def test_outcome_mapping_and_seats(self):
        rows = batch_to_rows(batch(["left", "right", "draw", "left"]),
                             batch(["draw", "left", "right", "left"]),
                             "Glaceon vs Hoopa", seed=10)
        self.assertEqual([r["side"] for r in rows], [0, 0, 1, 1])
        self.assertEqual([r["candidate"] for r in rows], [0, 1, 0, 1])
        self.assertEqual([r["seed"] for r in rows], [10, 11, 12, 13])

    def test_incomplete_rejected(self):
        old = batch(["left"])
        old["failed"] = 1
        with self.assertRaises(ValueError):
            batch_to_rows(old, batch(["left"]), "A", seed=10)

    def test_mismatched_seed_rejected(self):
        with self.assertRaises(ValueError):
            batch_to_rows(batch(["left"]), batch(["left"], seed=11), "A", seed=10)

    def test_screen_never_automatically_promotes(self):
        a = batch(["right"] * 120)
        b = batch(["left"] * 120)
        report = screen_batches([(a, b, "A", 10)])
        self.assertFalse(report["production_ready"])
        self.assertEqual(report["evidence_level"], "simulation_screening_not_causal")


if __name__ == "__main__":
    unittest.main()
