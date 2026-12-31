import inspect,unittest,sys
from unittest.mock import patch,Mock
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace as NS
from random import Random
from tools.trace275 import FIELDS
from tools.rolling399 import Rolling,run_rolling
from tools.checkpoint469 import CheckpointRolling,run_checkpoint_rolling
from ismcts_rolling_trial import run_rolling_trial,rolling_trial_match
from checkpoint_trial_backend import run_checkpoint_trial

# Self-contained synthetic fixtures from earlier checkpoint tests.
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


def battle():
    return NS(players=[Player(),Player()],turn=4,current=0,first=0,
              _in_turn=True,finished=False,stadium=None,retreat_cost=lambda *a:1,
              rng="identical")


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


def snapshot(b):
    return (b.current,b.turn,b.finished,b.rng.getstate(),tuple((p.points,tuple(tuple(m.energy) for m in p.all_in_play())) for p in b.players))


class TestEngine(Engine):
    def __init__(self,*a,**kw):
        super().__init__(*a,**kw);self.moved=False
    def retreat(self,mon):
        super().retreat(mon);self.moved=True

class ThreeTurns:
    def __init__(self,lines):pass
    def play_turn(self,b):
        if b.turn>=9:
            b.finished=True;b.winner=0 if len(b.players[0].active.energy)>=2 else 1;return
        b.turn+=1;b.current=0
        p=b.players[0];p.energy_used=False;p.retreated=False

def args(seed):return (Prior,ThreeTurns,([],[]),((),()),{},seed,0,TestEngine,snapshot)
def ignore_time(r,key):return {k:v for k,v in r.items() if k!=key}

class TestCheckpoint469(unittest.TestCase):
    def test_frozen_policy_source(self):
        old=inspect.getsource(Rolling.evaluate);new=inspect.getsource(CheckpointRolling.evaluate)
        self.assertEqual(new,old.replace('run_game(self.args,ctl)','self.replay(self.args,ctl)'))
    def test_adapter_exact_and_isolated(self):
        a,b=args(789000000),args(789000001)
        baseline=[ignore_time(run_rolling_trial(x),'elapsed_seconds') for x in (a,b)]
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(run_checkpoint_trial,(a,b)))
        self.assertEqual(baseline,[ignore_time(x,'elapsed_seconds') for x in results])
        self.assertTrue(all(len(x['decisions'])>1 for x in results))
    def test_optional_entry_point_routes_to_candidate(self):
        params=Mock()
        modules=dict(battle_audit=NS(AuditedBattle=TestEngine),batch_runner=NS(MODE_AGENTS={"strategic":ThreeTurns}),
                     pilot_ablation=NS(_state=snapshot),neural195=NS(Neural195Direct=Prior,parameters=params))
        with patch.dict(sys.modules,modules),patch("checkpoint_trial_backend.run_checkpoint_trial",return_value={"verified":True}) as fast:
            value=rolling_trial_match([],[],[],[],{},seed=789000003,offset=3)
            self.assertEqual(value,{"verified":True})
            fast.assert_called_once()
            self.assertEqual(fast.call_args.args[0][5:7],(789000003,3))
            params.assert_called_once()
    def test_audit_carry_exact(self):
        a=args(789000002)
        self.assertEqual(ignore_time(run_rolling(a,audit=True),'seconds'),
                         ignore_time(run_checkpoint_rolling(a,audit=True),'seconds'))
if __name__=='__main__':unittest.main()
