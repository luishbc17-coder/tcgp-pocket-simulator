import json
import unittest
from collections import Counter
from test_boundary280 import battle, snapshot, Old
from tools.oracle295 import Controller, zone_options, retreat_options, replay, attack_options
from tools.analysis295 import jobs, N, CAPS, summarize, validate_row, START

class TestOracle(unittest.TestCase):
    def test_schedule(self):
        seen=set()
        counts=Counter()
        decks={}
        for worker in range(20):
            for opp,i,j,seeds in jobs(worker):
                self.assertFalse(seen.intersection(seeds))
                self.assertTrue(0<=i<96 and 0<=j<96)
                seen.update(seeds)
                counts[opp]+=len(seeds)
                decks.setdefault(opp,set()).add(i)
        self.assertEqual(seen,set(range(START,START+4800)))
        self.assertEqual(dict(counts),{0:2400,1:2400})
        self.assertEqual([len(x) for x in decks.values()],[96,96])
        self.assertEqual(N*(1+sum(CAPS.values())),62400)
        self.assertEqual(sum(s%8==0 for s in seen),600)

    def test_exact_replay(self):
        b=battle()
        options=zone_options(b)
        c=Controller(42,0,snapshot)
        self.assertIsNone(c.choose(b,"attach","attach",options,None,"standard"))
        c.finish()
        rec=c.records["attach"]
        branch=Controller(42,0,snapshot,rec,1)
        self.assertEqual(branch.choose(b,"attach","attach",options,None,"standard"),1)
        with self.assertRaises(ValueError):
            branch.check(b,"attach",options[0])
        event=branch.check(b,"attach",options[1])
        event["done"]=True
        branch.finish()
        b.rng="changed"
        branch=Controller(42,0,snapshot,rec,1)
        with self.assertRaisesRegex(ValueError,"state/RNG"):
            branch.choose(b,"attach","attach",options,None,"standard")

    def test_legal_standard_targets(self):
        b=battle()
        self.assertEqual(list(retreat_options(b)),[None,1])
        b.players[0].active.energy=[]
        self.assertEqual(retreat_options(b),{None:None})
        b.turn=0
        self.assertEqual(zone_options(b),{None:None})
        b.turn=1
        self.assertEqual(list(zone_options(b)),[None,0,1])
        b.players[0].energy_used=True
        self.assertEqual(zone_options(b),{None:None})

    def test_full_replay_with_fake_engine(self):
        class Engine:
            def __init__(self,*args,seed,force_first,collect_trace,**kwargs):
                self.__dict__.update(battle().__dict__)
                self.current=self.first=force_first
                self.rng=seed
                self.winner=None
                self.moved=False
            def retreat_cost(self,*args): return 1
            def retreat(self,destination):
                self.moved=True
                self.players[self.current].active.energy.pop()
            def attach(self,mon): mon.energy.append("fire")
        class Prior(Old):
            def play_turn(self,b):
                p=b.players[b.current]
                selected=self._coordinate_action(b,"energy",None)
                if selected is not None:b.attach(selected)
                selected=self._coordinate_action(b,"retreat",None)
                if selected is not None:b.retreat(selected)
                b.turn+=1
                b.current=1-b.current
        class Opponent:
            def __init__(self,lines): pass
            def play_turn(self,b):
                b.finished=True
                b.winner=0 if b.moved else 1
        out=replay(Prior,Opponent,([],[]),((),()),{},START,0,Engine,snapshot)
        self.assertEqual(out["baseline"],"right")
        self.assertEqual(out["events"]["retreat"]["tests"][0]["outcome"],"left")
        self.assertEqual(len(out["events"]["attach"]["tests"]),2)
        self.assertNotIn("snapshot",json.dumps(out))
        self.assertNotIn('"rng"',json.dumps(out))
        validate_row(out,0)

    def test_no_double_count(self):
        def event(kind, outcome, subtype="standard"):
            return dict(event=dict(kind=kind,selected=None,legal=[None,1],turn=3,subtype=subtype),
                        eligible_calls=1,planned=[1],tests=[dict(choice=1,outcome=outcome,terminal_delta=[0]*4)])
        rows=[
            dict(seed=START,baseline="right",events={"attach":event("attach","left"),"retreat":event("retreat","left")}),
            dict(seed=START+1,baseline="draw",events={"attach":event("attach","left")}),
            dict(seed=START+8,baseline="left",events={"retreat":event("retreat","right")}),
            dict(seed=START+2,baseline="right",events={"attach":event("attach","draw")})]
        for i,r in enumerate(rows): validate_row(r,i)
        result=summarize(rows)
        self.assertEqual(result["hindsight_gain_pp"],50)
        self.assertEqual(result["loss_to_win"],1)
        self.assertEqual(result["draw_to_win"],1)
        self.assertEqual(result["loss_to_draw"],1)
        self.assertEqual(result["sampled_wins_with_harmful_alternative"],1)
        self.assertEqual(result["tested_alternatives"],5)
        self.assertGreater(summarize(rows,"attach")["hindsight_gain_pp"]+summarize(rows,"retreat")["hindsight_gain_pp"],result["hindsight_gain_pp"])
        rows[0]["events"]["attach"]["tests"]=[]
        with self.assertRaisesRegex(ValueError,"Missing"):
            validate_row(rows[0],0)

    def test_cap(self):
        b=battle()
        c=Controller(42,0,snapshot)
        c.choose(b,"attack","attack",{None:None,**{i:object() for i in range(12)}},None,"multiple_attacks")
        self.assertEqual(len(c.records["attack"]["alternatives"]),4)
        c.finish()

if __name__=="__main__":unittest.main()
