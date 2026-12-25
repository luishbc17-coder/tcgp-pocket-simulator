import unittest
from tools.diagnose_learned_mobility_losses import diagnose_sweep


class LossDiagnosticsTests(unittest.TestCase):
    def test_losses_and_gains_are_separated(self):
        rows = [
            {"seed": 1, "actor": 0, "baseline_winner": 0, "candidate_winner": 1,
             "scenario": "a", "mobility_retreats": 2, "mobility_trace": [{"action": "retreat:0"}]},
            {"seed": 2, "actor": 0, "baseline_winner": 1, "candidate_winner": 0,
             "scenario": "b", "mobility_retreats": 1, "mobility_trace": []}]
        report = diagnose_sweep([{"retreat_margin": 0.05, "rows": rows}])
        self.assertEqual(report["groups"][0]["loss_seeds"], [1])
        self.assertEqual(report["groups"][0]["gain_seeds"], [2])
        self.assertTrue(report["no_holdout_selection"])
        self.assertEqual(report["groups"][0]["losses_with_retreat"], 1)
        self.assertEqual(report["groups"][0]["losses_without_retreat"], 0)
        self.assertEqual(report["groups"][0]["gain_scenarios"], {"b": 1})
        self.assertEqual(report["groups"][0]["net_wins_delta"], 0)
        self.assertEqual(report["groups"][0]["scenario_net_wins_delta"], {"a": -1, "b": 1})
        self.assertTrue(report["groups"][0]["retreat_association_only"])

    def test_empty_group(self):
        report = diagnose_sweep([{"retreat_margin": 0.15, "rows": []}])
        self.assertEqual(report["groups"][0]["losses"], 0)
        self.assertEqual(report["groups"][0]["scenario_net_wins_delta"], {})


if __name__ == "__main__":
    unittest.main()
