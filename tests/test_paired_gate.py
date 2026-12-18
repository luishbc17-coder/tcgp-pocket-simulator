import unittest
from paired_gate import paired_report


class PairedGateTests(unittest.TestCase):
    def test_clear_improvement(self):
        rows = [dict(matchup="A", seed=i, side=i % 2,
                     baseline=0, candidate=1) for i in range(120)]
        report = paired_report(rows)
        self.assertTrue(report["accepted"])
        self.assertEqual(report["overall"]["delta"], 1)

    def test_reject_regression(self):
        rows = ([dict(matchup="A", seed=i, side=i % 2,
                      baseline=0, candidate=1) for i in range(120)] +
                [dict(matchup="B", seed=i, side=i % 2,
                      baseline=1, candidate=0) for i in range(120)])
        report = paired_report(rows)
        self.assertFalse(report["accepted"])
        self.assertIn("B", report["regression_risks"])

    def test_reject_duplicate(self):
        row = dict(matchup="A", seed=1, side=0, baseline=0, candidate=1)
        with self.assertRaises(ValueError):
            paired_report([row, row])

    def test_reject_underpowered(self):
        rows = [dict(matchup="A", seed=i, side=i % 2,
                     baseline=0, candidate=1) for i in range(10)]
        self.assertFalse(paired_report(rows)["accepted"])


if __name__ == "__main__":
    unittest.main()
