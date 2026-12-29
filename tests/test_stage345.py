import unittest
from test_turn310 import card,fixture
from test_support315 import Engine,Prior,Rival,snapshot
from tools.stage345 import intermediate,play,evaluate
from tools.repeat320 import simulate
from tools.analysis345 import START,N,jobs,validate
from tools.turn310 import options,probabilities,heuristic


class StageEngine(Engine):
    def __init__(self,*a,**kw):
        super().__init__(*a,**kw)
        p=self.players[0]
        p.deck=[card("evo1",stage=1,parent="basic") for _ in range(3)]+[card("other")]


class StagePrior(Prior):
    def play_turn(self,b):
        self._targeted_search_supporter_when_useful(b)
        p=b.players[b.current]
        evo=next((c for c in p.hand if c.stage==1),None)
        if evo is not None:p.active.card=evo;p.hand.remove(evo)
        b.current=1-b.current;b.turn+=1


def args():
    return (StagePrior,Rival,([],[]),((),()),{},START,0,StageEngine,snapshot)


class StageTest(unittest.TestCase):
    def test_schedule(self):
        seeds=[s for w in range(20) for *_,ss in jobs(w) for s in ss]
        self.assertEqual(seeds,list(range(START,START+N)))

    def test_goal_is_new_and_public(self):
        b=StageEngine(seed=1,force_first=0,collect_trace=False)
        g=intermediate(b);o=options(b);p=probabilities(b,g,o)
        self.assertEqual(g["target_stage"],1);self.assertEqual(g["targets"],["evo1"])
        self.assertTrue(g["ready"]);self.assertGreater(p["research"],.4)
        b.players[0].deck.reverse()
        self.assertEqual(p,probabilities(b,intermediate(b),options(b)))

    def test_replay_and_reference_equivalence(self):
        rec,out,n,end=play(*args());old,_,_,old_end,_=simulate(*args(),"repeat")
        self.assertEqual((out,end),(old,old_end))
        self.assertEqual(n,1);self.assertIsNotNone(rec)
        row=evaluate(*args(),rec);validate(row)
        for w in row["worlds"]:
            self.assertEqual(w["results"]["research"]["evolved"],1)
            self.assertEqual(w["results"]["delegate"]["evolved"],0)
            self.assertEqual(w["results"]["research"]["outcome"],w["results"]["delegate"]["outcome"])
        with self.assertRaisesRegex(ValueError,"Exact"):
            play(*args(),dict(rec,state=None),"research",0)

    def test_excludes_covered_stage2(self):
        args0=(Prior,Rival,([],[]),((),()),{"stage1":"basic"},START,0,Engine,snapshot)
        rec,out,n,end=play(*args0);self.assertIsNone(rec);self.assertEqual(n,0)
        old,_,_,old_end,_=simulate(*args0,"repeat")
        self.assertEqual((out,end),(old,old_end))

if __name__=="__main__":unittest.main()
