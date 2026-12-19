import unittest
from dataclasses import replace
from copy import deepcopy
from unittest.mock import patch
from battle_engine import Battle,InPlay,Card,Attack
from test_ablation_v09211 import varied
from test_match_diagnostics import deck
from deck_pilot import planner_from_adaptive,describe
from action_adaptive import fit_adaptive
from self_play import entry,make_agent,policy_id
from training_agent import Profile
from opening_model import opening_policy,FEATURES as OPEN_FEATURES
from turn_combo import fast_draw_policy
from development_model import (gap,choices,FEATURES,development_policy,integrated_policy,collect_case,_proof_feasible)
from winning_turn import WinProofPilot

class DevelopmentTests(unittest.TestCase):
    def setUp(self):
        self.base=planner_from_adaptive(entry('base',Profile(energy=True,mobility=True).export(),fit_adaptive([])))
        self.opening=dict(schema=1,features=list(OPEN_FEATURES),weights=[.01]*len(OPEN_FEATURES),cutoff=.01,reference_id=policy_id(fast_draw_policy(self.base)))
        ref=opening_policy(self.base,self.opening)
        self.dev=dict(schema=1,features=list(FEATURES),weights=[.01]*len(FEATURES),cutoff=.01,reference_id=policy_id(ref))
        self.policy=development_policy(self.base,self.opening,self.dev)
    def test_typed_energy_gap(self):
        self.assertEqual(gap(('water','water','colorless'),['water','fire'],('water','fire')),1)
        self.assertEqual(gap(('water','water','colorless'),['water','fire','fire'],('fire',)),8)
        self.assertEqual(gap(('water','colorless'),['water','fire'],('water','fire')),0)
    def test_identity_and_invalid(self):
        integrated=integrated_policy(self.base,self.opening,self.dev)
        agent=make_agent({},integrated)
        self.assertIsInstance(agent,WinProofPilot)
        self.assertEqual(describe(integrated)['integrated_reference'],policy_id(self.policy))
        self.assertNotEqual(policy_id(integrated),policy_id(self.policy))
        with self.assertRaises(ValueError):development_policy(self.base,self.opening,dict(self.dev,reference_id='bad'))
    def test_hidden_invariance_and_no_mutation(self):
        b=Battle(varied(),deck('rival'),seed=14,force_first=0)
        b.current=0;b.turn=4;b._in_turn=True
        p,f=b.players
        p.active=InPlay(Card('atk','Attacker','pokemon',hp=100,points=1,element='water',attacks=(Attack('Hit',('water','water'),60),)))
        p.bench=[InPlay(Card('bench','Bench','pokemon',hp=80,points=1,element='water',attacks=(Attack('Hit',('water',),20),)))]
        p.turns_taken=2;p.zone_energy='water';p.zone_next='water';p.energy_used=False
        p.hand=[];p.starting_roster=(p.active.card,p.bench[0].card)
        f.active=InPlay(Card('foe','Foe','pokemon',hp=120,points=1,element='water',attacks=(Attack('Hit',('water',),40),)))
        f.bench=[]
        agent=make_agent({},self.policy);agent._context_battle=b
        before=deepcopy(b.players);state=b.rng.getstate()
        v=choices(agent,b,p,p.active)
        self.assertTrue(v);self.assertEqual(len(v[0][1]),len(FEATURES))
        self.assertEqual(b.players,before);self.assertEqual(b.rng.getstate(),state)
        f.hand=[replace(c,id='secret') for c in f.hand];f.deck.reverse();p.deck.reverse();f.zone_next='secret';b.rng.random()
        self.assertEqual(v,choices(agent,b,p,p.active))
        self.assertTrue(_proof_feasible(b))
        p.zone_energy=None;p.energy_used=True
        self.assertFalse(_proof_feasible(b))
    def test_reference_comparison(self):
        from test_evolution_v0919 import EvolutionTests
        from sequence_benchmark import benchmark
        get,core,cards,opt,rivals=EvolutionTests().setup_data()
        policies=[fast_draw_policy(self.base),opening_policy(self.base,self.opening),self.policy,integrated_policy(self.base,self.opening,self.dev)]
        with patch('sequence_benchmark._compiler',return_value=get):
            report=benchmark(cards,{'focus':2},['water'],['focus'],core,core,rivals,policies=policies,seed=3101,games=32,workers=1,objective='competitive')
        c=report['development_comparison']
        self.assertTrue(c[self.policy['name']]['paired'])
        self.assertTrue(c[policies[3]['name']]['paired'])
        self.assertEqual(c[policies[3]['name']]['reference'],self.policy['name'])
    def test_capture_replay(self):
        row,n=collect_case(varied(),deck('rival'),('water',),('water',),{},Profile(energy=True,mobility=True),self.base['model'],self.opening,15470,0)
        self.assertGreaterEqual(n,1)
        if row:self.assertEqual(n,2+len(row['alternatives']))

if __name__=='__main__':unittest.main()
