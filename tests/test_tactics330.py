import unittest
from random import Random
from test_teach300 import fixture,Old
from tools.tactics330 import play,evaluate,Tactical,MAX_OPTIONS
from tools.analysis330 import START,N,jobs,validate,fit,choose,summarize


class Engine:
    def __init__(self,*a,seed,force_first,collect_trace,**kw):
        self.__dict__.update(fixture().__dict__)
        self.current=self.first=force_first;self.rng=Random(seed)
        self.winner=None;self.log=[]
        for p in self.players:p.deck=[]
    def attach(self,mon):
        mon.energy.append("fire");self.players[self.current].energy_used=True
    def retreat(self,mon):
        p=self.players[self.current];p.active.energy.pop();p.active,p.bench[0]=mon,p.active
        p.retreated=True


class Prior(Old):
    def play_turn(self,b):
        a=self._coordinate_action(b,"energy",None)
        if a is not None:b.attach(a)
        r=self._coordinate_action(b,"retreat",None)
        if r is not None:b.retreat(r)
        b.turn+=1;b.current=1-b.current


class Opponent:
    def __init__(self,lines):pass
    def play_turn(self,b):
        b.finished=True;b.winner=0
        if len(b.players[0].active.energy)>1:b.players[0].points+=1


def snapshot(b):
    return (b.current,b.turn,b.finished,b.rng.getstate(),tuple((p.points,tuple(tuple(m.energy) for m in p.all_in_play())) for p in b.players))


def args():
    return (Prior,Opponent,([],[]),((),()),{},START,0,Engine,snapshot)


class TacticalTest(unittest.TestCase):
    def test_schedule(self):
        seeds=[s for w in range(20) for *_,ss in jobs(w) for s in ss]
        self.assertEqual(seeds,list(range(START,START+N)))

    def test_match_prefix_and_two_horizons(self):
        ctl,score,state=play(*args());_,plain,plain_state=play(*args(),plain=True)
        self.assertEqual((score,state),(plain,plain_state))
        rec=ctl.records["attach"]
        row=evaluate(*args(),rec);validate(row)
        idx=row["event"]["legal"].index(0);ref=row["event"]["legal"].index(None)
        for w in row["worlds"]:
            a=w["results"][idx];b=w["results"][ref]
            self.assertEqual(a["outcome"],b["outcome"])
            self.assertEqual(a["own"]["point_diff"],0)
            self.assertEqual(a["reply"]["point_diff"],1)
            self.assertEqual(b["reply"]["point_diff"],0)
        wrong=dict(rec,state=None)
        with self.assertRaisesRegex(ValueError,"Exact"):
            play(*args(),wrong,0,0)

    def test_fit_separation_and_local_improvement(self):
        ctl,_,_=play(*args());r=evaluate(*args(),ctl.records["attach"]);validate(r)
        rows=[dict(r,seed=START+i) for i in range(1,81) if i%5]
        m=fit(rows)
        self.assertEqual(r["event"]["legal"][choose(r,m)],0)
        result=summarize([r],m)
        self.assertEqual(result["delta_score"],0)
        self.assertEqual(result["delta_reply_points"],1)
        with self.assertRaisesRegex(ValueError,"leakage"):fit(rows+[r])

    def test_cap_is_explicit(self):
        b=Engine(seed=42,force_first=0,collect_trace=False)
        ctl=Tactical(42,0,snapshot)
        opts={None:None,**{i:object() for i in range(MAX_OPTIONS)}}
        ctl.choose(b,"attack","attack",opts,None,"multiple")
        self.assertEqual(ctl.capped["attack"],1)
        self.assertEqual(ctl.records,{})

    def test_invalid_missing_world(self):
        ctl,_,_=play(*args());r=evaluate(*args(),ctl.records["retreat"])
        r["worlds"].pop()
        with self.assertRaisesRegex(ValueError,"Missing worlds"):validate(r)

if __name__=="__main__":unittest.main()
