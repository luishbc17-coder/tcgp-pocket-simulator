import unittest
from paired_gate import paired_report


class PairedGateTests(unittest.TestCase):
    def test_clear_improvement(self):
        rows = [dict(matchup="A", seed=i, side=(i//2)%2, first=int(i%2==0),
                     baseline=0, candidate=1) for i in range(120)]
        report = paired_report(rows)
        self.assertTrue(report["accepted"])
        self.assertEqual(report["overall"]["delta"], 1)

    def test_reject_regression(self):
        rows = ([dict(matchup="A", seed=i, side=(i//2)%2, first=int(i%2==0),
                      baseline=0, candidate=1) for i in range(120)] +
                [dict(matchup="B", seed=i, side=(i//2)%2, first=int(i%2==0),
                      baseline=1, candidate=0) for i in range(120)])
        report = paired_report(rows)
        self.assertFalse(report["accepted"])
        self.assertIn("B", report["regression_risks"])

    def test_reject_duplicate(self):
        row = dict(matchup="A", seed=1, side=0, baseline=0, candidate=1)
        with self.assertRaises(ValueError):
            paired_report([row, row])

    def test_reject_underpowered(self):
        rows = [dict(matchup="A", seed=i, side=(i//2)%2, first=int(i%2==0),
                     baseline=0, candidate=1) for i in range(10)]
        self.assertFalse(paired_report(rows)["accepted"])


    def test_invalid_min_pairs(self):
        rows = [dict(matchup="A", seed=1, side=0, baseline=0, candidate=1)]
        for value in (-1, 0, 1, "100", True):
            with self.subTest(value=value), self.assertRaises(ValueError):
                paired_report(rows, min_pairs=value)

    def test_invalid_identity(self):
        base = dict(matchup="A", seed=1, side=0, baseline=0, candidate=1)
        for field, value in (("matchup", 1), ("matchup", ""), ("seed", []),
                             ("seed", True), ("side", True), ("side", 2)):
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                paired_report([{**base, field: value}])

    def test_invalid_outcomes_and_thresholds(self):
        base = dict(matchup="A", seed=1, side=0, baseline=0, candidate=1)
        for value in (True, float("nan"), 0.3, -1, 2):
            with self.subTest(value=value), self.assertRaises(ValueError):
                paired_report([{**base, "candidate": value}])
        for value in (float("nan"), -0.1, 1.1, True, "0.1"):
            with self.subTest(threshold=value), self.assertRaises(ValueError):
                paired_report([base], min_gain=value)

    def test_ties_and_losses(self):
        ties = [dict(matchup="A", seed=i, side=(i//2)%2, first=int(i%2==0), baseline=1, candidate=1)
                for i in range(120)]
        self.assertFalse(paired_report(ties)["accepted"])
        losses = [{**r, "candidate": 0} for r in ties]
        self.assertFalse(paired_report(losses)["accepted"])
        self.assertIn("A", paired_report(losses)["regression_risks"])


    def test_reject_one_sided_evaluation(self):
        rows = [dict(matchup="A", seed=i, side=0,
                     baseline=0, candidate=1) for i in range(120)]
        report = paired_report(rows)
        self.assertFalse(report["accepted"])
        self.assertFalse(report["balanced_sides"])

    def test_reject_uneven_sides(self):
        rows = [dict(matchup="A", seed=i, side=0 if i < 90 else 1,
                     baseline=0, candidate=1) for i in range(120)]
        self.assertFalse(paired_report(rows)["balanced_sides"])

    def test_adjust_for_multiple_matchups(self):
        rows = [dict(matchup=m, seed=i, side=(i//2)%2, first=int(i%2==0),
                     baseline=int(i % 3 == 0), candidate=int(i % 3 != 0))
                for m in ("A", "B", "C", "D") for i in range(120)]
        report = paired_report(rows)
        self.assertTrue(report["balanced_sides"])
        self.assertEqual(len(report["matchups"]), 4)
        self.assertLessEqual(report["matchups"]["A"]["ci_low"],
                             report["overall"]["ci_low"])

if __name__ == "__main__":
    unittest.main()
