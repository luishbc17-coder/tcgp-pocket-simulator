import unittest
from types import SimpleNamespace as NS
from collections import Counter
from test_boundary280 import battle, snapshot, Old
from tools.teach300 import (Teacher,teacher_probe,compact,expand,fit,estimate,policy,
                            THRESHOLD,VERSION,missing,TRAINABLE,collect)
from tools.analysis300 import train_jobs,val_jobs,observations,TRAIN_START,VAL_START
from tools.oracle295 import observed_battle,zone_options
import numpy as np


def fixture():
    b=battle()
    for p in b.players:
        p.hand=[]
        for mon in p.all_in_play():
            mon.can_attack=True
            mon.card.stage=0
            mon.card.retreat=1
            mon.card.name="basic"
            mon.available_attacks=[NS(cost=("fire","colorless"),damage=50)]
    return b


class TestTeaching(unittest.TestCase):
    def test_schedules_and_budget(self):
        train=[s for w in range(20) for *_,ss in train_jobs(w) for s in ss]
        val=[s for w in range(20) for *_,ss in val_jobs(w) for s in ss]
        self.assertEqual(set(train),set(range(TRAIN_START,TRAIN_START+4800)))
        self.assertEqual(len(train),len(set(train)))
        self.assertEqual(set(val),set(range(VAL_START,VAL_START+12000)))
        self.assertEqual(len(val),len(set(val)))
        self.assertFalse(set(train)&set(val))
        self.assertEqual(4800*9+240+24000,67440)

    def test_public_features_and_symmetry(self):
        b=fixture()
        a=compact(b,"attach",None,0)
        r=compact(b,"attach",0,None)
        np.testing.assert_allclose(expand(a),-expand(r))
        b.players[1].hand=["hidden private card"]
        b.players[1].selected_energy="hidden"
        b.rng="different"
        self.assertEqual(a,compact(b,"attach",None,0))
        self.assertEqual(len(expand(a)),304)
        self.assertEqual(missing(("fire","colorless"),["fire"]),1)
        self.assertEqual(missing(("fire","colorless"),["water","water"]),1)

    def test_fit_and_one_action_limit(self):
        b=fixture()
        a=compact(b,"attach",None,0)
        r=compact(b,"attach",0,None)
        model=fit([(a,1)]*60+[(r,-1)]*60)
        self.assertGreater(estimate(model,a),THRESHOLD)
        self.assertLess(estimate(model,r),-THRESHOLD)
        p=policy(Old,dict(version=VERSION,threshold=THRESHOLD,models={k:model for k in TRAINABLE}))({})
        self.assertIsNotNone(p._coordinate_action(b,"energy",None))
        self.assertIsNone(p._coordinate_action(b,"retreat",None))
        self.assertEqual(p.final_training_record(b,0),{"attach":1})

    def test_teacher_features_replay(self):
        b=fixture()
        c=Teacher(42,0,snapshot)
        options=zone_options(b)
        c.choose(b,"attach","attach",options,None,"standard")
        c.finish()
        rec=c.records["attach"]
        branch=Teacher(42,0,snapshot,rec,0)
        self.assertEqual(branch.choose(b,"attach","attach",options,None,"standard"),0)
        branch.check(b,"attach",b.players[0].active)["done"]=True
        branch.finish()

    def test_planned_evolution_hook_and_delay(self):
        class Planner(Old):
            def __init__(self,lines):
                self._turn_sequence_events=[]
                self.line_map=lines
            def _evolution_candidates(self,b):
                return [(0,NS(name="evo",id="e"),None)] if b.players[0].active.card.name=="basic" else []
            def _evolution_priority(self,*args):return 1
        class Engine:
            def evolve(self,mon,evo):
                mon.card=evo
        b=fixture()
        ctl=Teacher(42,0,snapshot)
        probe=teacher_probe(Planner,ctl)({})
        b.evolve=lambda mon,evo:(setattr(mon,"card",evo),ctl.check(b,"evolve",mon).update(done=True))
        probe._execute_planned_evolutions(b)
        ctl.finish()
        self.assertEqual(b.players[0].active.card.name,"evo")
        rec=ctl.records["evolution"]
        self.assertEqual(rec["event"]["subtype"],"planned_regular")
        b=fixture()
        branch=Teacher(42,0,snapshot,rec,False)
        probe=teacher_probe(Planner,branch)({})
        probe._execute_planned_evolutions(b)
        branch.finish()
        self.assertEqual(b.players[0].active.card.name,"basic")
        self.assertEqual(probe._turn_sequence_events,[])

    def test_complete_collection_and_baseline_equivalence(self):
        class Engine:
            def __init__(self,*args,seed,force_first,collect_trace,**kwargs):
                self.__dict__.update(fixture().__dict__)
                self.current=self.first=force_first
                self.rng=seed
                self.winner=None
                self.moved=False
            def attach(self,mon):mon.energy.append("fire")
            def retreat(self,mon):self.moved=True
        class Prior(Old):
            def play_turn(self,b):
                selected=self._coordinate_action(b,"energy",None)
                if selected is not None:b.attach(selected)
                selected=self._coordinate_action(b,"retreat",None)
                if selected is not None:b.retreat(selected)
                b.turn+=1
                b.current=1-b.current
        class Opponent:
            def __init__(self,lines):pass
            def play_turn(self,b):
                b.finished=True
                b.winner=0 if b.moved else 1
        snap=lambda b:(b.turn,b.rng,b.current,b.moved,
                       tuple(tuple(m.energy) for p in b.players for m in p.all_in_play()))
        row=collect(Prior,Opponent,([],[]),((),()),{},TRAIN_START,0,Engine,snap)
        self.assertTrue(row["plain_check"])
        self.assertEqual(row["baseline"],"right")
        self.assertEqual(row["events"]["retreat"]["tests"][0]["outcome"],"left")
        self.assertEqual(len(row["events"]["attach"]["tests"]),2)
        observations([row])

    def test_outcome_independent_examples(self):
        b=fixture()
        x=compact(b,"attach",None,0)
        event=dict(kind="attach",selected=None,legal=[None,0],turn=4,subtype="standard")
        def row(seed,base,out):
            return dict(seed=seed,baseline=base,events={"attach":dict(event=event,eligible_calls=1,
                tests=[dict(choice=0,outcome=out,x=x)])})
        a,c,m=observations([row(TRAIN_START+1,"left","right"),
            row(TRAIN_START+2,"right","left"),row(TRAIN_START,"draw","draw")])
        self.assertEqual([y for x,y in a["attach"]],[-1,1])
        self.assertEqual([y for x,y in c["attach"]],[0])
        self.assertEqual(m["attach"]["alternatives"],3)
        invalid=row(TRAIN_START+1,"left","right")
        invalid["events"]["attach"]["tests"]=[]
        with self.assertRaises(ValueError):observations([invalid])


if __name__=="__main__":unittest.main()
