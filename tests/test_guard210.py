from tools.guard210 import protect, measure
import unittest


class GuardTests(unittest.TestCase):
    def test_progress(self):
        for before in ("enable","build"):
            for after in ("skip","idle"):
                self.assertTrue(protect(before,after))
            for after in ("enable","build"):
                self.assertFalse(protect(before,after))

    def test_other_choices(self):
        self.assertFalse(protect("skip","idle"))
        self.assertFalse(protect("idle","enable"))

    def test_draws(self):
        rows=[(o,dict(moves={})) for o in ("left","right","draw")]
        self.assertEqual(measure(rows),dict(games=3,wins=1,draws=1,blocked=0))
