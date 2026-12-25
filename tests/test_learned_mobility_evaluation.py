import unittest

from tools.evaluate_learned_mobility import evaluate

WEIGHTS = {"source_cohort": "development",
           "weights": {"knockout_risk": -1.0, "offensive_readiness": 1.0,
                       "energy_cost": -0.5}}


def sample(improved=False, worsened=False):
    return {"action": "retreat:0", "improved": improved, "worsened": worsened,
            "features": {"scores": {
                "stay": {"knockout_risk": 0.8, "offensive_readiness": 0.2, "energy_cost": 0},
                "retreat:0": {"knockout_risk": 0.2, "offensive_readiness": 0.8, "energy_cost": 0.1}}}}


class ReservedEvaluationTests(unittest.TestCase):
    def test_correct_direction_and_no_win_rate_claim(self):
        result = evaluate(WEIGHTS, {"cohort": "reserved_seeds",
                                   "records": [sample(improved=True), sample(worsened=True)]})
        self.assertEqual(result["informative_decisions"], 2)
        self.assertEqual(result["correct_preference"], 1)
        self.assertEqual(result["preference_accuracy"], 0.5)
        self.assertFalse(result["policy_win_rate_measured"])

    def test_ties_not_counted_as_correct(self):
        zero = {"source_cohort": "development", "weights": {k: 0.0 for k in WEIGHTS["weights"]}}
        result = evaluate(zero, {"cohort": "reserved_seeds", "records": [sample(improved=True)]})
        self.assertEqual(result["correct_preference"], 0)
        self.assertEqual(result["tied_scores"], 1)

    def test_refuses_training_cohort(self):
        with self.assertRaises(ValueError):
            evaluate(WEIGHTS, {"cohort": "development", "records": []})


if __name__ == "__main__":
    unittest.main()
