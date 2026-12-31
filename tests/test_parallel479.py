import inspect
import unittest
from tools.checkpoint469 import CheckpointRolling,run_checkpoint_rolling
from tools.parallel479 import ParallelCheckpointRolling,run_parallel_rolling
from test_checkpoint469 import args

class Parallel479Test(unittest.TestCase):
    def test_only_independent_phases_changed(self):
        old=inspect.getsource(CheckpointRolling.evaluate)
        expected=old.replace('vals=[[branch(i,w)[0] for w in range(DISCOVERY)] for i in range(n)]','vals=self.independent(rec,tree,prefix,n,False)').replace('selection=[[branch(i,5000+w,True,True)[0]["outcome"] for w in range(SELECT)] for i in range(n)]','selection=self.independent(rec,tree,prefix,n,True)')
        self.assertEqual(inspect.getsource(ParallelCheckpointRolling.evaluate),expected)
    def test_exact_multiple_workers(self):
        baseline=run_checkpoint_rolling(args(789000000));baseline.pop('seconds')
        self.assertTrue(baseline['anchors'])
        for w in (2,4):
            actual,phases=run_parallel_rolling(args(789000000),w);actual.pop('seconds')
            self.assertEqual(baseline,actual)
            self.assertEqual(len(phases),2*len(actual['anchors']))
    def test_refuses_unsupported_options(self):
        for w in (0,1,8):
            with self.assertRaises(ValueError):run_parallel_rolling(args(789000000),w)
        with self.assertRaises(ValueError):run_parallel_rolling(args(789000000),2,audit=True)
