import unittest
from tools.replay225 import allowed, fit, panel, fingerprint
from types import SimpleNamespace
from random import Random
from copy import deepcopy


class Replay(unittest.TestCase):
    def test_history(self):
        b=SimpleNamespace(turn=2,current=1,players=[1,2],stadium=None,rng=Random(5))
        clone=deepcopy(b)
        self.assertEqual(fingerprint(b),fingerprint(clone))
        clone.rng.random()
        self.assertNotEqual(fingerprint(b),fingerprint(clone))

    def test_safety(self):
        o=dict(score=1,immediate_ko=False,survives_worst_visible_reply=True)
        self.assertTrue(allowed(o,o))
        for change in (dict(score=32),dict(immediate_ko=True),dict(survives_worst_visible_reply=False)):
            self.assertFalse(allowed(o,dict(o,**change)))

    def test_fit(self):
        self.assertGreater(fit([([1],1),([-1],-1)])[0],0)
        with self.assertRaises(ValueError):
            fit([([0],2)])

    def test_holdout(self):
        keys=list(range(337))
        parts=[panel(keys,keys[:96],str(i))[0] for i in [*range(12),"fresh","replica"]]
        self.assertEqual(len(set(sum(parts,[]))),112)
        with self.assertRaises(ValueError):
            panel(keys,keys[-96:],"fresh")
