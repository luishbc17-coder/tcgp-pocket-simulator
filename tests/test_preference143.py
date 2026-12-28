import unittest
from unittest.mock import patch
from tools.preference143 import split

class Holdout(unittest.TestCase):
    def test_disjoint_cohorts(self):
        decks = {str(i): {"signature": str(i)} for i in range(80)}
        audit = {"decks": {k: {"eligible": True, "signature": k} for k in decks}}
        with patch("tools.preference143.eligible_decks", return_value=decks), patch("tools.preference143.audit_registered_decks", return_value=audit):
            groups = split([])
        self.assertEqual([len(g) for g in groups], [16, 6, 8])
        self.assertEqual(len({d["signature"] for g in groups for d in g}), 30)


class PairedMetrics(unittest.TestCase):
    def test_paired_delta_and_interval(self):
        from tools.preference143 import paired_metrics
        m = paired_metrics(15, 23, 5600)
        self.assertAlmostEqual(m['delta_pp'], -8/56)
        self.assertEqual(m['discordant'], 38)
        self.assertLess(m['ci95_pp'][0], m['delta_pp'])
        self.assertGreater(m['ci95_pp'][1], 0)
        with self.assertRaises(ValueError):
            paired_metrics(4, 5, 8)
