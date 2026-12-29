import unittest
from copy import deepcopy
from test_support315 import Engine,Prior,Rival,snapshot
from test_turn310 import fixture
from tools.resource325 import play,evaluate,public
from tools.turn310 import options,WORLDS
from tools.analysis325 import START,N,jobs,fit,choose,validate,summarize,MEASURES,DELEGATE


class ResourceTest(unittest.TestCase):
    def test_schedule(self):
        seeds=[s for w in range(20) for *_,ss in jobs(w) for s in ss]
        self.assertEqual(seeds,list(range(START,START+N)))

    def test_unhandled_exact_replay(self):
        args=(Prior,Rival,([],[]),((),()),{},START,0,Engine,snapshot)
        r,_,n=play(*args)
        self.assertEqual(n,1);self.assertIsNone(r["context"]["goal"])
        result=evaluate(*args,r);validate(result)
        self.assertEqual(len(result["worlds"]),WORLDS)
        wrong=dict(r,state=None)
        with self.assertRaisesRegex(ValueError,"Exact"):
            play(*args,wrong,"research",0)

    def test_frozen_covered_goal_not_sampled(self):
        args=(Prior,Rival,([],[]),((),()),{"stage1":"basic"},START,0,Engine,snapshot)
        r,_,n=play(*args)
        self.assertIsNone(r);self.assertEqual(n,0)

    def test_no_hidden_opponent_inputs(self):
        b=fixture();ctx=public(b,options(b),None,{})
        b.players[0].deck.reverse();b.players[1].hand.reverse();b.players[1].deck.reverse()
        self.assertEqual(ctx,public(b,options(b),None,{}))

    def test_fit_and_dev_separation(self):
        b=fixture();c=public(b,options(b),None,{})
        def row(s):
            d={a:dict(outcome="left" if a=="research" else "right",**{k:0 for k in MEASURES}) for a in c["options"]}
            return dict(seed=s,context=c,worlds=[dict(world=w,results=d) for w in range(WORLDS)])
        training=[row(START+s) for s in range(100) if s%5!=0]
        model=fit(training)
        self.assertEqual(choose(c,model),"research")
        dev=row(START);validate(dev)
        self.assertEqual(summarize([dev],model)["learned_delta_score"],1)
        with self.assertRaisesRegex(ValueError,"leakage"):fit(training+[dev])

    def test_protect_unmeasured_options(self):
        b=fixture();ctx=public(b,options(b),None,{})
        self.assertEqual(choose(ctx,{}),DELEGATE)

if __name__=="__main__":unittest.main()
