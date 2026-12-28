import hashlib
import unittest
from tools.point_mobility149 import replication_panel, exact_p, SEED_BASE


class ReplicationTests(unittest.TestCase):
    def setUp(self):
        self.keys = [f"signature-{i}" for i in range(80)]
        self.ordered = sorted(self.keys, key=lambda s: hashlib.sha256(s.encode()).digest())

    def test_fully_disjoint_panel(self):
        cohort, fresh, pairs = replication_panel(reversed(self.keys), self.ordered[64:72])
        self.assertEqual(cohort, self.ordered[72:80])
        self.assertEqual(cohort, fresh)
        self.assertEqual(len(pairs), 28)
        self.assertFalse(set(cohort) & set(self.ordered[:72]))

    def test_partial_panel_only_new_matchups(self):
        cohort, fresh, pairs = replication_panel(self.ordered[:75])
        self.assertEqual(len(fresh), 3)
        self.assertTrue(all(a in fresh or b in fresh for a,b in pairs))
        self.assertEqual(len(pairs), 18)
        self.assertFalse(set(cohort) & set(self.ordered[:64]))

    def test_seed_only_and_invalid_panel(self):
        cohort, fresh, pairs = replication_panel(self.ordered[:72])
        self.assertEqual(fresh, [])
        self.assertEqual(cohort, self.ordered[64:72])
        self.assertEqual(len(pairs), 28)
        with self.assertRaises(ValueError):
            replication_panel(self.ordered[:71])
        with self.assertRaises(ValueError):
            replication_panel(self.keys, ["unexpected"])

    def test_exact_test_and_seeds(self):
        self.assertAlmostEqual(exact_p(10,3), 756/8192)
        self.assertEqual(exact_p(0,0), 1)
        self.assertEqual(exact_p(5,5), 1)
        self.assertAlmostEqual(exact_p(10,3), exact_p(3,10))
        seeds = [SEED_BASE + i*1000 + side*200 + k
                 for i in range(28) for side in range(2) for k in range(200)]
        self.assertEqual(len(set(seeds)), len(seeds))
        self.assertGreater(min(seeds), 148999999)
