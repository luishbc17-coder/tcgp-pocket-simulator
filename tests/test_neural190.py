import unittest
import numpy as np
from types import SimpleNamespace as Obj
from tools.neural190 import board, alternatives, predict, fit


class Tests(unittest.TestCase):
    def test_public_only(self):
        m=Obj(max_hp=90,damage=20,energy=[],card=Obj(points=1),status="",available_attacks=[])
        p=Obj(active=m,bench=[],points=1)
        a=board(p)
        p.hand=["hidden"]
        p.deck=["hidden"]
        self.assertEqual(a,board(p))
        self.assertEqual(len(a),27)

    def test_protection(self):
        d=dict(attach=0,score=40,immediate_ko=False,survives_worst_visible_reply=True)
        options=[d,dict(d,attach=1,score=0),dict(d,attach=2,immediate_ko=True),
                 dict(d,attach=3,survives_worst_visible_reply=False)]
        self.assertEqual(alternatives(options,d,"attach"),[d])

    def test_learning_and_freeze(self):
        samples=[([1,0],1),([0,1],0)]*128
        model=fit(samples)
        a=predict(np.eye(2),model)
        self.assertGreater(a[0],a[1])
        np.testing.assert_array_equal(a,predict(np.eye(2),fit(samples)))
        np.testing.assert_array_equal(a,predict(np.eye(2),model))

    def test_invalid(self):
        with self.assertRaises(ValueError):
            fit([([1],1),([float("nan")],0)])
