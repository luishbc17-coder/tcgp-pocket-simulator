import unittest
from test_turn310 import fixture,card
from test_tactics330 import Engine,Prior,snapshot
from tools.teacher350 import play,world_state,choose_best,DISCOVERY,CONFIRM
from tools.analysis350 import START,N,WORKERS,jobs,validate,summarize

class TestEngine(Engine):
    def __init__(self,*a,**kw):
        super().__init__(*a,**kw);self.moved=False
    def retreat(self,mon):
        super().retreat(mon);self.moved=True

class Rival:
    def __init__(self,lines):pass
    def play_turn(self,b):
        total=sum(len(m.energy) for m in b.players[0].all_in_play())
        b.finished=True
        b.winner=0 if b.moved and total==2 else (None if total>2 else 1)

class SearchTest(unittest.TestCase):
    def test_live_two_consecutive_choices(self):
        args=(Prior,Rival,([],[]),((),()),{},START,0,TestEngine,snapshot)
        old,_,_=play(*args);new,ds,_=play(*args,search=True)
        self.assertEqual(old["outcome"],"right");self.assertEqual(new["outcome"],"left")
        self.assertEqual([d["kind"] for d in ds],["attach","retreat"])
        self.assertEqual([d["chosen"]!=d["baseline"] for d in ds],[True,True])
        self.assertEqual(ds[1]["confirmation"][0][0]["outcome"],"draw")
        r=dict(seed=START,old=old,new=new,decisions=ds)
        validate(r);self.assertEqual(summarize([r])["verdict"],"STOP_OR_REDIRECT")

    def test_hidden_partition_order_irrelevance(self):
        a,b=fixture(),fixture()
        b.players[0].deck.reverse()
        # Equivalent unseen multiset and hand size, different real partition.
        f=b.players[1]
        f.hand[0],f.deck[0]=f.deck[0],f.hand[0]
        f.hand.reverse();f.deck.reverse()
        own=[x.id for x in a.players[0].hand]
        world_state(a,START,2,11);world_state(b,START,2,11)
        for i in range(2):
            self.assertEqual([x.id for x in a.players[i].hand],[x.id for x in b.players[i].hand])
            self.assertEqual([x.id for x in a.players[i].deck],[x.id for x in b.players[i].deck])
        self.assertEqual([x.id for x in a.players[0].hand],own)
        self.assertEqual(a.rng.getstate(),b.rng.getstate())

    def test_ties_prefer_reference_and_margin(self):
        left=dict(outcome="left");right=dict(outcome="right")
        self.assertEqual(choose_best([[left]*DISCOVERY,[left]*DISCOVERY],1),1)
        self.assertEqual(choose_best([[right]*DISCOVERY,[left]+[right]*(DISCOVERY-1)],0),0)
        self.assertEqual(choose_best([[right]*DISCOVERY,[left]*DISCOVERY],0),1)

    def test_schedule(self):
        self.assertEqual([s for w in range(WORKERS) for *_,s,k in jobs(w)],list(range(START,START+N)))

if __name__=="__main__":unittest.main()
