import json,unittest
from collections import Counter
from test_teacher350 import TestEngine,Rival
from test_tactics330 import Prior,snapshot
from test_rolling399 import ThreeTurns
from tools.expanded414 import compare
from tools.rolling399 import run_rolling
from tools.analysis414 import validate,stats,jobs,WORKERS,N,START

class ExpansionTest(unittest.TestCase):
    def test_same_turn_and_control(self):
        args=(Prior,Rival,([],[]),((),()),{},START,0,TestEngine,snapshot)
        r=compare(args);validate(r)
        assert len(r["anchors"])>=2
        self.assertEqual([d["kind"] for d in r["anchors"]],["attach","retreat"])
        self.assertTrue(r["anchors"][1]["same_turn"])
        baseline=run_rolling(args,audit=False)
        self.assertEqual(r["four"],baseline["result"])
        self.assertEqual(r["four_anchors"],baseline["anchors"])
        q=stats([r]);self.assertGreater(q["expanded"]["root_rate"],q["four"]["root_rate"])
        self.assertEqual(q["same_turn"]["states"],1)
        broken=json.loads(json.dumps(r));broken["anchors"][1]["same_turn"]=False
        with self.assertRaisesRegex(ValueError,"Repeated category"):validate(broken)
    def test_repeated_turns_and_audit(self):
        args=(Prior,ThreeTurns,([],[]),((),()),{},START,0,TestEngine,snapshot)
        r=compare(args);validate(r)
        self.assertGreaterEqual(len(r["anchors"]),2)
        self.assertEqual(r["four"],run_rolling(args,audit=False)["result"])
        r["control_rollouts"]+=1
        with self.assertRaisesRegex(ValueError,"Accounting"):validate(r)
    def test_schedule(self):
        rows=[r for w in range(WORKERS) for r in jobs(w)]
        self.assertEqual([r[4] for r in rows],list(range(START,START+N)))
        self.assertEqual(Counter((p,o) for p,o,*_ in rows),{(0,0):32,(0,1):32,(1,0):32,(1,1):32})
if __name__=="__main__":unittest.main()
