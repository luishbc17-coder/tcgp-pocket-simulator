import unittest
import numpy as np
from tools.diagnostics265 import transitions


class Transitions(unittest.TestCase):
    def test_draws(self):
        r=transitions(np.array([[0,1,0,0,.5],[0,.5,0,0,0],[0,0,0,0,1],[0,1,0,0,0]]))
        self.assertEqual(r["points"],-1)
        self.assertEqual(r["changes"]["WD"],1)
        self.assertEqual(r["changes"]["DR"],1)
        self.assertEqual(r["pp"],-25)

    def test_bad_score(self):
        with self.assertRaises(ValueError):
            transitions(np.array([[0,1,0,0,.3]]))
