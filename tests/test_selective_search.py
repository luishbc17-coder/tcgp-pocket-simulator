import unittest
from copy import deepcopy
from dataclasses import replace
from collections import Counter
from unittest.mock import patch
from battle_engine import Battle
from training_agent import Profile
from action_adaptive import fit_adaptive
from deck_pilot import planner_from_adaptive,factories,versus,describe
from self_play import entry,policy_id,make_agent
from position_value import FEATURES as POSITION_FEATURES
from selective_search import (FEATURES,fit_gate,collect_case,vector,challenger,
                              selective_policy,direct_policy)
from turn_combo import fast_draw_policy,FastDrawPilot
from batch_runner import run_technical_batch
from test_ablation_v09211 import varied
from test_match_diagnostics import deck
from sequence_benchmark import benchmark
from test_evolution_v0919 import EvolutionTests

class SelectiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base=planner_from_adaptive(entry('Adaptativa',Profile(energy=True,mobility=True).export(),fit_adaptive([])))
        # Synthetic, deterministic signal for fit/calibration mechanics only.
        rows=[]
        for i in range(1200):
            x=[0.]*len(FEATURES);x[0]=1.;x[1]=float(i%2);x[2]=float(i%2)
            rows.append(dict(seed=i,features=x,reference=int(i%2==0),alternative=int(i%2==1)))
        cls.rows=rows;cls.gate=fit_gate(rows,policy_id(cls.base))
        cls.fast=fast_draw_policy(cls.base)
        cls.direct=direct_policy(cls.base,cls.gate)
        cls.a=varied();cls.b=deck('rival')
        v=dict(schema=1,features=list(POSITION_FEATURES),target='left_win',weights=[.02]*len(POSITION_FEATURES),brier=.2,baseline=.25)
        d=dict(name='Rival',cards=dict(Counter(c.id for c in cls.b)),energy_types=['water'])
        with patch('monte_carlo.load_compiled_deck',return_value=cls.b):
            cls.sel=selective_policy(cls.base,dict(decks=[d]),[],v,cls.gate)

    def test_calibration_and_reference_guard(self):
        self.assertGreater(self.gate['cutoff'],0)
        self.assertEqual(self.gate,fit_gate(self.rows,policy_id(self.base)))
        with self.assertRaises(ValueError):fit_gate(self.rows+[self.rows[0]],policy_id(self.base))
        bad=deepcopy(self.gate);bad['reference_id']='other'
        with self.assertRaises(ValueError):direct_policy(self.base,bad)
        self.assertEqual(describe(self.direct)['selective_reference'],policy_id(self.fast))
        self.assertNotEqual(policy_id(self.sel),policy_id(self.direct))

    def test_features_no_hidden_ids_or_rng(self):
        b=Battle(self.a,self.b,seed=3,force_first=0);b.begin_turn()
        pilot=make_agent({},self.fast)
        actions=(('trainer','research',None),)
        before=vector(pilot,b,actions)
        f=b.players[1];f.hand=[replace(c,id='hidden') for c in f.hand];f.deck.reverse();b.rng.random()
        self.assertEqual(before,vector(pilot,b,actions))
        self.assertEqual(len(before),len(FEATURES))

    def test_verified_counterfactual_replay(self):
        found=[]
        for i in range(12):
            r,n=collect_case(self.a,self.b,('water',),('water',),{},Profile(**self.base['profile']),self.base['model'],44000000+i,i)
            if r:
                self.assertEqual(n,3)
                self.assertIn(r['reference'],(0,1));self.assertIn(r['alternative'],(0,1))
                found.append(r)
        self.assertTrue(found)

    def test_safe_batch_and_reference_comparison(self):
        for policy in (self.direct,self.sel):
            args=dict(games=16,seed=42000000,keep_replay=False,collect_details=False,collect_outcomes=True,agent_mode='strategic',agent_factories=factories(versus(policy,None)))
            x=run_technical_batch(self.a,self.b,('water',),('water',),**args)
            self.assertEqual(x['failed'],0,x['errors'])
            t=x['pilot_counts']['left']
            self.assertLessEqual(t.get('direct_changes',0),32)
            self.assertLessEqual(t.get('selective_searches',0),32)
        get,core,base,opt,rivals=EvolutionTests().setup_data()
        with patch('sequence_benchmark._compiler',return_value=get):
            result=benchmark(base,{'focus':2},['water'],['focus'],core,core,rivals,
                             policies=[self.fast,self.direct,self.sel],seed=21,games=32,workers=1,objective='competitive')
        self.assertEqual(len(result['selective_comparison']),2)
        self.assertTrue(all(r['paired'] for r in result['selective_comparison'].values()))

if __name__=='__main__':unittest.main()
