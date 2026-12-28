import unittest
from tools.guard212 import preserve, delta


class ActiveTests(unittest.TestCase):
    def test_guard(self):
        for reason in ("skip","idle","build"):
            self.assertTrue(preserve(0,"enable",reason))
        self.assertFalse(preserve(0,"enable","enable"))
        self.assertFalse(preserve(1,"enable","build"))
        self.assertFalse(preserve(0,"build","idle"))

    def test_delta(self):
        rows=[dict(a=(a,),b=(b,)) for a,b in (("draw","left"),("left","right"),("left","draw"))]
        self.assertEqual(delta(rows,"a","b"),1)
