import unittest
from test_turn310 import fixture
from test_teacher350 import TestEngine,Rival
from test_tactics330 import Prior,snapshot
from tools.pairedismcts374 import run,compact_key,ARMS,TRAIN_WORLDS,VERIFY_WORLDS
from tools.ismcts355 import ROOT
from tools.analysis374 import START,N,WORKERS,jobs,validate,summarize,crossfit_gap

class PairedTreeTest(unittest.TestCase):
    def test_abstraction_ignores_opponent_hidden_state(self):
        a,b=fixture(),fixture()
        foe=b.players[1];foe.hand[0],foe.deck[0]=foe.deck[0],foe.hand[0];b.rng.seed(587)
        def key(x,kind="attach"):
            return compact_key(x,kind,kind,{None:None,0:x.players[0].active},None,"test",[(ROOT,0)])
        self.assertEqual(key(a),key(b))
        b.players[0].hand.pop()
        self.assertNotEqual(key(a),key(b))
    def test_replay_and_balanced_roots(self):
        args=(Prior,Rival,([],[]),((),()),{},START,0,TestEngine,snapshot)
        r=run(args);validate(r)
        self.assertIsNotNone(r["anchor"])
        d=r["anchor"]
        for arm in ARMS:
            self.assertTrue(all(v[0]==TRAIN_WORLDS for v in d["plans"][arm]["root_visits"]))
            self.assertEqual(len(d["plans"][arm]["confirmed"][str(d["flat"])]),VERIFY_WORLDS)
        self.assertEqual(summarize([r])["anchors"],1)
        self.assertFalse(summarize([r])["promoted"])
        d["plans"]["compact"]["root_visits"][0][0]+=1
        with self.assertRaisesRegex(ValueError,"paired tree"):validate(r)
    def test_crossfit_not_in_sample_max(self):
        h=VERIFY_WORLDS//2
        a=[dict(outcome="left")]*h+[dict(outcome="right")]*h
        b=list(reversed(a))
        self.assertEqual(crossfit_gap([a,b],0),-.5)
    def test_schedule(self):
        self.assertEqual([s for w in range(WORKERS) for *_,s,k in jobs(w)],list(range(START,START+N)))
if __name__=="__main__":unittest.main()
