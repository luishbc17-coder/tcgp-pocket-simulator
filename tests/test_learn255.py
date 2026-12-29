import unittest
from tools.learn255 import choose, features, fit
from tools.learn250 import fit as baseline

class LearnTests(unittest.TestCase):
    def test_frozen_and_isolated(self):
        x=[1.]*36
        z=features([.2]*8,[.5]*5,x)
        weights=fit([(x+z,1,"control")])
        self.assertEqual(weights["control"],baseline([(x,1,"control")])["control"])
        self.assertFalse(any(weights["profile"][24:]))
        self.assertFalse(any(weights["risk"][:24]))
        weights.update(control=[0.]*36,all=[1.]*29)
        for mode in ("prior","retreat"):
            self.assertFalse(choose(weights,mode,"attach","control",x,z))
        self.assertTrue(choose(weights,"attach","attach","control",x,z))
        with self.assertRaises(ValueError):
            fit([(x+z[:-1],1,"control")])
