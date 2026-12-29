import unittest
from test_teacher350 import TestEngine,Rival
from test_tactics330 import Prior,snapshot
from tools.suffix360 import run,TRAIN_WORLDS,VERIFY_WORLDS
from tools.analysis360 import START,N,WORKERS,jobs,validate,summarize
class SuffixTest(unittest.TestCase):
    def test_fixed_root_with_live_suffix_and_independent_worlds(self):
        args=(Prior,Rival,([],[]),((),()),{},START,0,TestEngine,snapshot)
        r=run(args);validate(r);d=r["anchor"]
        self.assertIsNotNone(d)
        self.assertEqual(d["root_visits"][d["root"]][0],TRAIN_WORLDS)
        self.assertTrue(all(v[0]==0 for i,v in enumerate(d["root_visits"]) if i!=d["root"]))
        self.assertEqual(len(d["confirmation"]),VERIFY_WORLDS)
        self.assertEqual(r["old"]["outcome"],"draw")
        self.assertEqual(r["new"]["outcome"],"left")
        self.assertGreater(d["actual_changes"],0)
        self.assertEqual(summarize([r])["verdict"],"FREEZE_TREE_AND_REDIRECT")
    def test_schedule(self):
        self.assertEqual([s for w in range(WORKERS) for *_,s,k in jobs(w)],list(range(START,START+N)))
    def test_detect_root_tamper(self):
        args=(Prior,Rival,([],[]),((),()),{},START,0,TestEngine,snapshot)
        r=run(args);r["anchor"]["root_visits"][0][0]+=1
        with self.assertRaisesRegex(ValueError,"Fixed root"):validate(r)
if __name__=="__main__":unittest.main()
