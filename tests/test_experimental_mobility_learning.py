import unittest
from experimental_mobility_learning import fit_weights, training_examples


def record(improved=False, worsened=False, action="retreat:0"):
    return {"action": action, "improved": improved, "worsened": worsened,
            "features": {"scores": {
                "stay": {"knockout_risk": 0.9, "offensive_readiness": 0.2, "energy_cost": 0.0},
                "retreat:0": {"knockout_risk": 0.1, "offensive_readiness": 0.8, "energy_cost": 0.5}}}}


class LearningTests(unittest.TestCase):
    def test_ties_not_labeled_as_wins(self):
        self.assertEqual(training_examples([record()]), [])

    def test_noop_stay_not_used(self):
        self.assertEqual(training_examples([record(True, action="stay")]), [])

    def test_deterministic_fit(self):
        data = [record(True), record(True), record(worsened=True)]
        first = fit_weights(data)
        self.assertEqual(first, fit_weights(data))
        self.assertEqual(first["training_examples"], 3)
        self.assertFalse(first["production_promoted"])

    def test_empty_training_rejected(self):
        with self.assertRaises(ValueError):
            fit_weights([record()])


if __name__ == "__main__":
    unittest.main()
