import unittest
from tools.preference128 import compare


class PairTests(unittest.TestCase):
    def test_direction_and_seed(self):
        a={1:("left",[("a",[1],False)])}
        b={1:("right",[("a",[1],True)])}
        self.assertEqual(list(compare(a,b)),[(1,[1],-1,True)])
        with self.assertRaises(ValueError):
            list(compare(a,{}))

    def test_drift_and_unexplained_outcome(self):
        a={1:("left",[("a",[1],False)])}
        for trial in [{1:("left",[("b",[1],True)])},{1:("draw",[("a",[1],False)])}]:
            with self.assertRaises(ValueError):
                list(compare(a,trial))
