import unittest
import json
from types import SimpleNamespace as NS
from tools.trace275 import FIELDS
from tools.boundary280 import probe_class, check_action, ensure_legal, replay_pair
from tools.analysis280 import jobs, summarize, transition, GROUPS, PER_GROUP


def opt(slot):
    return dict(attach=slot,retreat=slot,**{k:0 for k in FIELDS})


def mon():
    return NS(max_hp=100,damage=20,energy=["fire"],card=NS(points=1),
              status=None,available_attacks=[],can_retreat=True)


class Player:
    def __init__(self):
        self.active=mon()
        self.bench=[mon()]
        self.points=0
        self.energy_used=False
        self.selected_energy="fire"
        self.retreated=False
        self.retreat_discount=0

    def all_in_play(self):
        return [self.active,*self.bench]


class Old:
    def __init__(self,lines):
        pass

    def pick(self,p,foe,opts,default,kind):
        return default

    def _retreat_option(self,b):
        p,foe=b.players
        opts=[opt(None),opt(1)]
        best=self.pick(p,foe,opts,opts[0],"retreat")
        return p.all_in_play()[best["retreat"]] if best["retreat"] is not None else None

    def _coordinate_action(self,b,kind,proposed):
        return proposed


class New:
    def pick(self,p,foe,opts,default,kind):
        return opts[-1]


def battle():
    return NS(players=[Player(),Player()],turn=4,current=0,first=0,
              _in_turn=True,finished=False,stadium=None,retreat_cost=lambda *a:1,
              rng="identical")


def snapshot(b):
    return b.rng,b.turn


class TestBoundary(unittest.TestCase):
    def test_only_final_boundary_and_exact_replay(self):
        records,active={},{}
        b=battle()
        old=probe_class(Old,New,snapshot,records,active)({})
        proposal=old._retreat_option(b)
        self.assertEqual(records,{}) # hypothetical calls are not checkpoints
        self.assertIsNone(old._coordinate_action(b,"retreat",proposal))
        self.assertTrue(active["retreat"]["done"])
        self.assertEqual(records["retreat"]["event"]["old"][0],None)
        branch={}
        candidate=probe_class(Old,New,snapshot,records,branch,"retreat")({})
        destination=candidate._coordinate_action(b,"retreat",candidate._retreat_option(b))
        self.assertIs(destination,b.players[0].bench[0])
        self.assertFalse(branch["retreat"]["done"])
        self.assertIs(check_action(branch,b,0,"retreat",destination),branch["retreat"])
        with self.assertRaises(ValueError):
            check_action(branch,b,0,"retreat",b.players[0].active)
        branch["retreat"]["done"]=True
        self.assertIsNone(candidate._coordinate_action(b,"retreat",candidate._retreat_option(b)))

    def test_rng_mismatch_fails(self):
        b=battle()
        records={}
        old=probe_class(Old,New,snapshot,records,{})({})
        old._coordinate_action(b,"retreat",old._retreat_option(b))
        b.rng="different"
        new=probe_class(Old,New,snapshot,records,{},"retreat")({})
        with self.assertRaisesRegex(ValueError,"state/RNG"):
            new._coordinate_action(b,"retreat",new._retreat_option(b))

    def test_legality_and_no_hidden_export(self):
        b=battle()
        ensure_legal(b,"retreat",1)
        b.players[0].active.energy=[]
        with self.assertRaisesRegex(ValueError,"Illegal retreat"):
            ensure_legal(b,"retreat",1)
        b.players[0].energy_used=True
        with self.assertRaisesRegex(ValueError,"Illegal energy"):
            ensure_legal(b,"attach",0)

    def test_full_replay_with_fake_engine(self):
        class Engine:
            def __init__(self,*args,seed,force_first,collect_trace,**kwargs):
                self.players=[Player(),Player()]
                self.turn=4
                self.current=self.first=force_first
                self._in_turn=True
                self.finished=False
                self.winner=None
                self.stadium=None
                self.rng=seed
                self.moved=False

            def retreat_cost(self,*args):
                return 1

            def retreat(self,destination):
                p=self.players[self.current]
                p.active.energy.pop()
                p.active,destination=destination,p.active
                p.bench=[destination]
                self.moved=True

        class Prior(Old):
            def play_turn(self,b):
                selected=self._coordinate_action(b,"retreat",self._retreat_option(b))
                if selected is not None:
                    b.retreat(selected)
                b.turn+=1
                b.current=1-b.current

        class Opponent:
            def __init__(self,lines):
                pass

            def play_turn(self,b):
                b.finished=True
                b.winner=0 if b.moved else 1

        out=replay_pair(Prior,New,Opponent,([],[]),((),()),{},432000000,0,Engine,snapshot)
        self.assertEqual(out["baseline"],"right")
        self.assertEqual(out["events"]["retreat"]["outcome"],"left")
        self.assertNotIn("snapshot",json.dumps(out))
        self.assertNotIn('"rng"',json.dumps(out))

    def test_schedule(self):
        seeds=set()
        for w in range(20):
            for i,j,ss in jobs(w):
                self.assertTrue(0<=i<96 and 0<=j<96)
                self.assertFalse(seeds.intersection(ss))
                seeds.update(ss)
        self.assertEqual(len(seeds),GROUPS*PER_GROUP)
        self.assertGreater(min(seeds),421_016_000)
        self.assertLessEqual(3*len(seeds),80000)

    def test_report_draws_and_skip(self):
        r=dict(outcome="draw",terminal_delta=[1,0,0,-1],baseline_later=False,alternate_later=True)
        result=summarize([("right",r),("left",r)])
        self.assertEqual(result["delta_pp"],0)
        self.assertEqual(result["better"],1)
        self.assertEqual(result["worse"],1)
        self.assertEqual(transition("retreat",dict(old=[None],new=[1])),"stay_to_move")
