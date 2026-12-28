import unittest
from types import SimpleNamespace as Obj
from tools.diagnostic205 import ending, check_replay


class Tests(unittest.TestCase):
    def test_limit(self):
        b=Obj(winner=None,turn=30,players=[Obj(active=True,points=i) for i in (1,2)])
        self.assertEqual(ending(b,1,30),dict(reason="turn_limit",turn=30,score=[2,1]))
        b.turn=20
        self.assertEqual(ending(b,0,30)["reason"],"unknown")

    def test_simultaneous(self):
        b=Obj(winner=None,turn=30,players=[Obj(active=True,points=3) for i in (0,1)])
        self.assertEqual(ending(b,0,30)["reason"],"simultaneous")

    def test_divergence(self):
        expected={9:[9,"left","right","draw"]}
        check_replay({9:("draw",{})},expected,3)
        with self.assertRaises(ValueError):
            check_replay({9:("draw",{})},expected,1)
