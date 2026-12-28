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
