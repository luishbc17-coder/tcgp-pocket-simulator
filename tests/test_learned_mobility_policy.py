import unittest
from unittest.mock import patch
from learned_mobility_policy import choose_learned_mobility
from tactical_mobility_experiment import MobilityCandidate


class LearnedPolicyTests(unittest.TestCase):
    def test_prefer_lower_risk_with_learned_weights(self):
        weights = {"source_cohort": "development", "weights": {
            "knockout_risk": -1, "offensive_readiness": 0, "energy_cost": 0}}
        candidates = [MobilityCandidate("stay", True, 0.9, 0.5, 0),
                      MobilityCandidate("retreat:0", True, 0.1, 0.3, 0.4)]
        with patch("learned_mobility_policy.mobility_candidates", return_value=candidates):
            self.assertEqual(choose_learned_mobility(None, weights).action_id, "retreat:0")

    def test_reject_non_development_weights(self):
        with self.assertRaises(ValueError):
            choose_learned_mobility(None, {"source_cohort": "reserved_seeds",
                "weights": {"knockout_risk": 1, "offensive_readiness": 1, "energy_cost": 1}})


if __name__ == "__main__":
    unittest.main()
