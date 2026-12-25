import unittest
from tools.mobility_evidence_gate import assess_evidence


class EvidenceGateTests(unittest.TestCase):
    def setUp(self):
        self.diagnostics = [{"cohort": "reserved_seeds", "informative_decisions": 10}]

    def test_retrospective_does_not_promote(self):
        self.assertFalse(assess_evidence(self.diagnostics)["promote"])

    def test_unreplicated_prospective_does_not_promote(self):
        evidence = {"reserved_decks": True, "reserved_seeds": True,
                    "paired_games": 320, "wins_delta": 10,
                    "regressions": 0, "replicated": False}
        self.assertFalse(assess_evidence(self.diagnostics, prospective=evidence)["promote"])

    def test_regressions_block_promotion(self):
        evidence = {"reserved_decks": True, "reserved_seeds": True,
                    "paired_games": 320, "wins_delta": 10,
                    "regressions": 1, "replicated": True}
        self.assertFalse(assess_evidence(self.diagnostics, prospective=evidence)["promote"])

    def test_nonreserved_cohort_rejected(self):
        with self.assertRaises(ValueError):
            assess_evidence([{"cohort": "development"}])


if __name__ == "__main__":
    unittest.main()
