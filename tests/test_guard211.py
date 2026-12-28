from tools.guard211 import prefer_ready, measure
import unittest


class GuardTests(unittest.TestCase):
    def test_gap(self):
        self.assertTrue(prefer_ready(2,3))
        for a,b in ((2,2),(3,2),(0,1),(None,3),(2,None)):
            self.assertFalse(prefer_ready(a,b))

    def test_draws(self):
        rows=[(o,dict(moves={})) for o in ("left","right","draw")]
        self.assertEqual(measure(rows),dict(games=3,wins=1,draws=1,blocked=0))
