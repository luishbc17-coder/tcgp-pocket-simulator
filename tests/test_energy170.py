import unittest
from random import Random
from tools.energy170 import choose, update, validate, FEATURES


class PilotTests(unittest.TestCase):
    def setUp(self):
        self.w = [0.0]*len(FEATURES)
        self.a = dict(score=10,attach=0,attack=None,current_damage=0,immediate_ko=False,
                      survives_worst_visible_reply=True,incoming_risk=0,retreat_cost=0,setup_bonus=0)
        self.b = dict(self.a, attach=1,score=9)

    def test_frozen(self):
        weights = tuple(self.w)
        self.assertIs(choose([self.a,self.b],weights,None)[0],self.a)
        self.w[1] = 1
        self.assertIs(choose([self.a,self.b],self.w,None)[0],self.b)
        self.assertIsNone(choose([self.a,self.b],self.w,None)[1])

    def test_learning(self):
        a = choose([self.a,self.b],self.w,Random(7))
        self.assertEqual(a,choose([self.a,self.b],self.w,Random(7)))
        win = update(self.w,[("left",[a[1]])])
        self.assertNotEqual(win,self.w)
        self.assertEqual(win,[-x for x in update(self.w,[("right",[a[1]])])])
        self.assertEqual(self.w,update(self.w,[("draw",[a[1]])]))

    def test_guards(self):
        for alt in (dict(self.b,score=-10),dict(self.b,immediate_ko=True)):
            self.assertIsNone(choose([self.a,alt],self.w,Random(0))[1])

    def test_invalid(self):
        for failed, records in ((1,{5:("left",[])}),(0,{}),(0,{5:("invalid",[])})):
            with self.assertRaises(ValueError):
                validate(dict(failed=failed,completed=1),records,5,1)
