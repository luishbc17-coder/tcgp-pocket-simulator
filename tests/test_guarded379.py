import unittest
from test_teacher350 import TestEngine,Rival
from test_tactics330 import Prior,snapshot
from tools.guarded379 import run,guard,SELECT,TRAIN
from tools.analysis379 import START,N,WORKERS,jobs,validate,summarize
class GuardedTest(unittest.TestCase):
    def test_paired_guard_high_concordance(self):
        a=["right"]*SELECT;b=a.copy();b[:24]=["left"]*24
        self.assertEqual(guard([a,b],0)[0],1)
        b=a.copy();b[:2]=["left"]*2
        self.assertEqual(guard([a,b],0)[0],0)
        self.assertEqual(guard([a,a],0)[0],0)
    def test_incomplete(self):
        with self.assertRaises(ValueError):guard([["left"]*SELECT,["right"]],0)
    def test_replay_and_budget(self):
        r=run((Prior,Rival,([],[]),((),()),{},START,0,TestEngine,snapshot))
        validate(r);d=r["anchor"];self.assertIsNotNone(d)
        self.assertTrue(all(v[0]==TRAIN for v in d["root_visits"]))
        self.assertFalse(summarize([r])["promoted"])
        r["simulations"]+=1
        with self.assertRaisesRegex(ValueError,"Budget"):validate(r)
    def test_schedule(self):
        self.assertEqual([s for w in range(WORKERS) for *_,s,k in jobs(w)],list(range(START,START+N)))
if __name__=="__main__":unittest.main()
