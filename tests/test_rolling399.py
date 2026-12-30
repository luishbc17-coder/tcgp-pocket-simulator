import unittest
from test_teacher350 import TestEngine,Rival
from test_tactics330 import Prior,snapshot
from ismcts_trial import run_trial
from tools.rolling399 import run_rolling,compare,terminal_only,CONFIRM,CAP
from tools.analysis399 import validate,summarize,jobs,WORKERS,N,START
class ThreeTurns:
    def __init__(self,lines):pass
    def play_turn(self,b):
        if b.turn>=9:
            b.finished=True;b.winner=0 if len(b.players[0].active.energy)>=2 else 1;return
        b.turn+=1;b.current=0
        p=b.players[0];p.energy_used=False;p.retreated=False
class RollingTest(unittest.TestCase):
    def test_single_root_exact(self):
        args=(Prior,Rival,([],[]),((),()),{},705000000,0,TestEngine,snapshot)
        a=run_trial(args);b=run_rolling(args,1,False)
        self.assertEqual(b["result"],terminal_only(a["result"]))
        self.assertEqual(b["simulations"]+1,a["simulations"])
        self.assertEqual(b["anchors"][0]["root"],a["decision"]["root"])
    def test_successive_prefix_and_carry(self):
        args=(Prior,ThreeTurns,([],[]),((),()),{},705000000,0,TestEngine,snapshot)
        r=compare(args);validate(r);a=r["anchors"]
        self.assertFalse(summarize([r])["promoted"])
        self.assertGreaterEqual(len(a),2)
        self.assertLessEqual(len(a),CAP)
        self.assertEqual([x["turn"] for x in a],sorted(set(x["turn"] for x in a)))
        self.assertEqual(r["simulations"],1+sum(x["simulations"] for x in a))
        self.assertTrue(all(len(x["confirmation"])==CONFIRM for x in a))
        self.assertGreater(a[1]["prefix_records"],0)
    def test_schedule(self):
        self.assertEqual([t[4] for w in range(WORKERS) for t in jobs(w)],list(range(START,START+N)))
    def test_cap_validation(self):
        with self.assertRaises(ValueError):run_rolling((Prior,Rival,([],[]),((),()),{},705000000,0,TestEngine,snapshot),0)
if __name__=="__main__":unittest.main()
