"""Regression checks for evidence separation and honest benchmark labels."""
import unittest

from tools.experimental_mobility_paired_benchmark import validate_disjoint_cohorts


class MobilityBenchmarkCohortTests(unittest.TestCase):
    def test_distinct_seeds(self):
        cohorts = [
            {"cohort": "development", "records": [{"seed": 1}, {"seed": 2}]},
            {"cohort": "reserved", "records": [{"seed": 3}]},
        ]
        self.assertEqual(validate_disjoint_cohorts(cohorts), 3)

    def test_reused_seed_rejected(self):
        cohorts = [
            {"cohort": "development", "records": [{"seed": 1}]},
            {"cohort": "reserved", "records": [{"seed": 1}]},
        ]
        with self.assertRaisesRegex(AssertionError, "Seed 1 reused"):
            validate_disjoint_cohorts(cohorts)


if __name__ == "__main__":
    unittest.main()
