import unittest
from test_teacher350 import TestEngine,Rival
from test_tactics330 import Prior,snapshot
from tools.guarded379 import run
from ismcts_trial import run_trial,assert_parity,MAX_ROLLOUTS,ROLLOUTS_PER_ACTION
class TrialTest(unittest.TestCase):
    def test_exact_frozen_parity(self):
        args=(Prior,Rival,([],[]),((),()),{},693000000,0,TestEngine,snapshot)
        a=run_trial(args);b=run(args);assert_parity(a,b)
        self.assertIsNotNone(a["decision"])
        self.assertEqual(a["simulations"],2+ROLLOUTS_PER_ACTION*len(a["decision"]["legal"]))
        self.assertLessEqual(a["simulations"],MAX_ROLLOUTS)
        self.assertTrue(a["experimental"])
        self.assertNotIn("audit",a["decision"])
    def test_reject_divergence(self):
        args=(Prior,Rival,([],[]),((),()),{},693000001,0,TestEngine,snapshot)
        a=run_trial(args);b=run(args);assert_parity(a,b)
        a["simulations"]+=1
        with self.assertRaisesRegex(ValueError,"budget"):assert_parity(a,b)
if __name__=="__main__":unittest.main()
