import json
import unittest
from unittest.mock import patch
from battle_engine import Card,Attack,InPlay
from battle_audit import AuditedBattle
from batch_runner import run_technical_batch
from decision_pilot import DecisionPilot
from pilot_benchmark import benchmark_pilots
from test_match_diagnostics import deck

class PilotTests(unittest.TestCase):
    def fixture(self, effect='leaf', retreat=2, energy=(), *, finish=False):
        b=AuditedBattle(deck('a'),deck('b'),seed=7,force_first=0)
        b.begin_turn(); p,foe=b.players
        p.active=InPlay(Card('weak','Weak','pokemon',hp=80,points=1,element='water',retreat=retreat,attacks=(Attack('Small',('water',),10),)),damage=60,energy=list(energy))
        p.bench=[InPlay(Card('strong','Strong','pokemon',hp=140,points=2,element='water',attacks=(Attack('Hit',('water',),100),)),energy=['water'])]
        foe.active=InPlay(Card('enemy','Enemy','pokemon',hp=100,points=1,element='water',attacks=(Attack('Threat',('water',),50),)),energy=['water'])
        p.hand=[Card(effect,effect,'supporter' if effect=='leaf' else 'item',effect=effect)]
        p.energy_used=True
        if finish: p.points=2
        return b,p,DecisionPilot()
    def test_leaf_unlocks_real_retreat(self):
        b,p,ai=self.fixture(); ai._leaf_retreat_when_useful(b)
        self.assertEqual(p.active.card.id,'strong'); self.assertTrue(p.supporter_used); self.assertTrue(p.retreated)
        self.assertEqual(ai.pilot_counts['leaf_used_for_retreat'],1)
    def test_speed_saves_attached_energy(self):
        b,p,ai=self.fixture('x_speed',1,('water',)); old=p.active
        ai._leaf_retreat_when_useful(b)
        self.assertEqual(p.active.card.id,'strong'); self.assertEqual(old.energy,['water']); self.assertFalse(p.supporter_used)
        self.assertEqual(ai.pilot_counts['x_speed_used_for_retreat'],1)
    def test_locked_and_winning_attack(self):
        b,p,ai=self.fixture(); p.trainer_locked=True
        ai._leaf_retreat_when_useful(b); self.assertFalse(p.retreated)
        b,p,ai=self.fixture('x_speed',1,('water',),finish=True)
        p.active.card=Card('finisher','Finisher','pokemon',hp=80,points=1,element='water',retreat=1,attacks=(Attack('KO',('water',),110),))
        ai._leaf_retreat_when_useful(b); self.assertFalse(p.retreated)
    def test_projection_does_not_mutate_battle_or_rng(self):
        b,p,ai=self.fixture('x_speed',1,('water',)); rng=b.rng.getstate()
        before=(p.active,p.active.energy[:],p.bench[:],p.hand[:],p.retreat_discount,list(b.log))
        ai._routes(b,p,b.players[1]); self.assertEqual(rng,b.rng.getstate())
        self.assertEqual(before,(p.active,p.active.energy[:],p.bench[:],p.hand[:],p.retreat_discount,list(b.log)))
    def test_discard_two_cost_is_not_all_attached_energy(self):
        b,p,ai=self.fixture()
        p.active=InPlay(Card('energy','Energy','pokemon',hp=140,points=1,element='water',attacks=(
            Attack('Discard two',('water',),60,effect='discard_2_self_random'),
            Attack('Discard all',('water',),70,effect='discard_all_self_energy'),
        )),energy=['water']*4)
        hit=ai._forecast(b,p.active,b.players[1].active,p.bench,owner=p)
        self.assertEqual(hit['attack'],'Discard two')

    def test_next_turn_values_ready_attacker_without_energy_zone(self):
        b,p,ai=self.fixture('x_speed',1,('water',))
        p.zone_next=None
        with patch.object(type(p), 'selected_energy', property(lambda self: None)):
            self.assertGreater(ai._next_value(b,p.active,p.bench,p,b.players[1]),0)

    def test_doomed_active_allows_forced_bench_promotion(self):
        b,p,ai=self.fixture('x_speed',1,('water',))
        p.zone_next=None
        p.active.energy=[]
        with patch.object(type(p), 'selected_energy', property(lambda self: None)):
            safe=ai._next_value(b,p.active,p.bench,p,b.players[1],active_doomed=False)
            doomed=ai._next_value(b,p.active,p.bench,p,b.players[1],active_doomed=True)
        self.assertGreater(safe,0)
        # With no legal retreat energy, the ready benched attacker is hard to
        # access while Active survives, but can be promoted after its KO.
        self.assertGreater(doomed,safe)

    def test_real_four_way_benchmark(self):
        a,b=deck('a'),deck('b'); left={'name':'A','cards':{'a':20},'energy_types':['water']}; right={'name':'B','cards':{'b':20},'energy_types':['water']}
        with patch('pilot_benchmark.load_compiled_deck',side_effect=lambda payload,raw:a if payload['name']=='A' else b):
            r=benchmark_pilots(left,{'B':right},[],games=16,seed=81,focus_ids=['a0'])
        self.assertEqual(r['completed'],64,r)
        self.assertEqual(set(r['screens']),{'old_old','new_old','old_new','new_new'})
        self.assertTrue(all(v['overall']['paired'] for v in r['contrasts'].values()))
        self.assertEqual(r['screens']['old_old']['rivals'][0]['pilot_counts']['left'],{})
        self.assertGreater(r['screens']['new_old']['rivals'][0]['pilot_counts']['left'].get('energy_evaluations',0),0)
        for s in r['screens'].values():
            row=s['rivals'][0]; self.assertEqual(row['round_seed'],81)
            self.assertEqual(sum(row['first_player_splits']['left_first'].values()),8)
            self.assertEqual(sum(row['seating_splits']['left_as_p0'].values()),8)
        json.dumps(r)
        print('Pilot benchmark synthetic:',{k:s['wins'] for k,s in r['screens'].items()})
    def test_legacy_control_unchanged(self):
        a,b=deck('a'),deck('b'); args=dict(games=12,seed=88,keep_replay=False,collect_details=False,collect_outcomes=True)
        x=run_technical_batch(a,b,('water',),('water',),agent_mode='strategic',**args)
        y=run_technical_batch(a,b,('water',),('water',),agent_modes=('strategic','strategic'),**args)
        self.assertEqual(x['round_outcomes'],y['round_outcomes'])

if __name__=='__main__': unittest.main()
