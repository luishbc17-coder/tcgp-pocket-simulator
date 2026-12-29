import unittest
from test_turn310 import fixture
from test_teacher350 import TestEngine,Rival
from test_tactics330 import Prior,snapshot
from tools.ismcts355 import play,information_key,InfoTree,ROOT,DEPTH
from tools.analysis355 import START,N,WORKERS,jobs,validate,metrics
from tools.teacher350 import play as flat_play,DISCOVERY,CONFIRM,SCORE
class ISMCTSTest(unittest.TestCase):
    def test_shares_information_not_private_partition(self):
        a,b=fixture(),fixture()
        b.players[0].deck.reverse()
        f=b.players[1];f.hand[0],f.deck[0]=f.deck[0],f.hand[0];f.hand.reverse();f.deck.reverse()
        b.rng.seed(100)
        def key(x):
            return information_key(x,"attach","attach",{None:None,0:x.players[0].active},"standard",[(ROOT,0)])
        self.assertEqual(key(a),key(b))
        b.players[0].hand.pop()
        self.assertNotEqual(key(a),key(b))
    def test_tree_visits_backups_and_frozen_selection(self):
        t=InfoTree(2)
        for _ in range(3):
            t.node("child",2);t.backup([(ROOT,0),("child",1)],1)
            t.backup([(ROOT,1),("child",0)],0)
        self.assertEqual(t.best("child",0,2),1)
        self.assertEqual(t.nodes[ROOT],[[3,3.],[3,0.]])
        self.assertEqual(t.depths[2],6)
        self.assertEqual(t.best("missing",0,2),0)
    def test_two_live_decisions_and_tree_branching(self):
        args=(Prior,Rival,([],[]),((),()),{},START,0,TestEngine,snapshot)
        old,fd,_=flat_play(*args,search=True)
        new,ds,_=play(args)
        self.assertEqual(len(ds),2)
        self.assertTrue(any(d["nodes"]>1 for d in ds))
        self.assertTrue(any(d["reused"]>0 for d in ds))
        self.assertEqual(ds[0]["flat"],fd[0]["chosen"])
        self.assertEqual(ds[0]["flat_means"],[sum(SCORE[x["outcome"]] for x in v)/DISCOVERY for v in fd[0]["discovery"]])
        self.assertEqual(len(ds[0]["confirmation"]),len(ds[0]["legal"]))
        self.assertTrue(all(len(v)==CONFIRM for v in ds[0]["confirmation"]))
        r=dict(old=old,new=new,decisions=ds);validate(r)
        self.assertIn("reply_points",metrics(ds[0]))
    def test_schedule(self):
        self.assertEqual([s for w in range(WORKERS) for *_,s,k in jobs(w)],list(range(START,START+N)))
if __name__=="__main__":unittest.main()
