import unittest
from collections import Counter
from test_rolling399 import ThreeTurns
from test_teacher350 import TestEngine,Rival
from test_tactics330 import Prior,snapshot
from tools.rolling404 import compare
from tools.analysis404 import START,N,WORKERS,jobs,validate,stats
from tools.rolling399 import run_rolling
class TestMatchedRolling(unittest.TestCase):
    def test_matched_and_frozen_parity(self):
        args=(Prior,ThreeTurns,([],[]),((),()),{},START,0,TestEngine,snapshot)
        r=compare(args);validate(r)
        original=run_rolling(args)
        self.assertEqual(original["result"],r["rolling"])
        self.assertGreaterEqual(len(r["anchors"]),2)
        self.assertEqual(original["simulations"],r["simulations"])
        for a,b in zip(original["anchors"],r["anchors"]):
            self.assertEqual(a,{k:v for k,v in b.items() if k!="equal_control"})
        self.assertIn("matched_later",stats([r]))
        r["control_rollouts"]+=1
        with self.assertRaisesRegex(ValueError,"accounting"):validate(r)
    def test_schedule(self):
        s=[t for w in range(WORKERS) for t in jobs(w)]
        self.assertEqual([t[4] for t in s],list(range(START,START+N)))
        self.assertEqual(Counter((p,o) for p,o,*_ in s),{(0,0):80,(0,1):80,(1,0):80,(1,1):80})
if __name__=="__main__":unittest.main()
