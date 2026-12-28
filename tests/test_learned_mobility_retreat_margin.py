import unittest
from unittest.mock import patch
from learned_mobility_policy import choose_learned_mobility
from tactical_mobility_experiment import MobilityCandidate

WEIGHTS = {"source_cohort": "development", "weights": {
    "knockout_risk": -1.0, "offensive_readiness": 0.0, "energy_cost": 0.0}}


class RetreatMarginTests(unittest.TestCase):
    def test_small_gain_does_not_trigger_retreat(self):
        options = [MobilityCandidate("stay", True, 0.50, 0.0, 0.0),
                   MobilityCandidate("retreat:0", True, 0.48, 0.0, 0.0)]
        with patch("learned_mobility_policy.mobility_candidates", return_value=options):
            self.assertEqual(choose_learned_mobility(None, WEIGHTS, retreat_margin=0.05).action_id, "stay")

    def test_large_gain_still_allows_retreat(self):
        options = [MobilityCandidate("stay", True, 0.90, 0.0, 0.0),
                   MobilityCandidate("retreat:0", True, 0.10, 0.0, 0.0)]
        with patch("learned_mobility_policy.mobility_candidates", return_value=options):
            self.assertEqual(choose_learned_mobility(None, WEIGHTS, retreat_margin=0.05).action_id, "retreat:0")

    def test_invalid_margin(self):
        with self.assertRaises(ValueError):
            choose_learned_mobility(None, WEIGHTS, retreat_margin=-0.1)


if __name__ == "__main__":
    unittest.main()
