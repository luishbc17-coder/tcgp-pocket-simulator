import unittest
from tools.mobility_training_signal_audit import audit_training_signal


class SignalAuditTests(unittest.TestCase):
    def test_separates_points_from_win_changes(self):
        records = [
            {"action": "retreat:0", "improved": True,
             "features": {"scores": {"stay": {"knockout_risk": 0, "offensive_readiness": 0, "energy_cost": 0},
                                      "retreat:0": {"knockout_risk": 1, "offensive_readiness": 0, "energy_cost": 0}}}},
            {"action": "stay", "point_margin_delta": 1},
            {"action": "retreat:0", "energy_delta": -1}]
        result = audit_training_signal(records)
        self.assertEqual(result["informative_win_labels"], 1)
        self.assertEqual(result["outcomes"]["points_changed_only"], 1)
        self.assertEqual(result["outcomes"]["energy_changed_only"], 1)
        self.assertEqual(result["unique_feature_deltas"], 1)

    def test_empty_dataset(self):
        result = audit_training_signal([])
        self.assertEqual(result["records"], 0)
        self.assertEqual(result["informative_win_labels"], 0)


if __name__ == "__main__":
    unittest.main()
