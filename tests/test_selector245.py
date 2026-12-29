import unittest
from tools.selector245 import fit, permitted, use_old


class Selection(unittest.TestCase):
    def test_guard(self):
        a=dict(immediate_ko=True,survives_worst_visible_reply=True)
        self.assertTrue(permitted(a,a))
        for key in a:
            self.assertFalse(permitted(a,{**a,key:False}))

    def test_state_dependent_choice(self):
        a=[1,1]+[0]*34
        b=[1,-1]+[0]*34
        w=fit([(a,1.),(b,-1.)]*20)
        self.assertTrue(use_old(a,w))
        self.assertFalse(use_old(b,w))
        with self.assertRaises(ValueError):
            fit([(a,2.)])
