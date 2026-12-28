from tools.mobility175 import decide, MOVE
from random import Random
import unittest


class RetreatTests(unittest.TestCase):
    def setUp(self):
        self.stay = dict(immediate_ko=False,survives_worst_visible_reply=True,score=0,
            current_damage=0,incoming_risk=30,retreat_cost=0,attack=None)
        self.move = dict(self.stay,score=17,retreat_cost=1)
        self.w = [0.0]*len(MOVE)

    def test_threshold(self):
        self.assertEqual(decide(self.stay,self.move,18,self.w,None),(False,None))
        self.assertEqual(decide(self.stay,dict(self.move,score=18),18,self.w,None),(True,None))

    def test_tactical_guards(self):
        for change in (dict(immediate_ko=True),dict(survives_worst_visible_reply=False),dict(score=50)):
            self.assertEqual(decide(self.stay,dict(self.move,**change),18,self.w,Random(1)),(None,None))

    def test_exploration(self):
        a=decide(self.stay,self.move,18,self.w,Random(3))
        self.assertEqual(a,decide(self.stay,self.move,18,self.w,Random(3)))
        self.assertEqual(len(a[1]),len(MOVE))
        self.assertEqual(self.w,[0.0]*len(MOVE))
