import unittest
from unittest.mock import patch
from collections import Counter
from copy import deepcopy
from dataclasses import replace
from battle_audit import AuditedBattle
from action_adaptive import fit_adaptive
from deck_pilot import planner_from_adaptive,factories,versus,describe
from self_play import entry,make_agent,policy_id
from position_value import FEATURES
from monte_carlo import rollout_policy,_hypotheses,sampled_battle,_seed,continuation,MAX_SEARCHES,SAMPLES
from training_agent import Profile,public_state
from batch_runner import run_technical_batch
from sequence_benchmark import benchmark
from test_ablation_v09211 import varied
from test_match_diagnostics import deck
from test_evolution_v0919 import EvolutionTests

class MonteCarloTests(unittest.TestCase):
    def setUp(self):
        self.a=varied();self.b=deck('rival')
        self.base=planner_from_adaptive(entry('Adaptativa',Profile(energy=True,mobility=True).export(),fit_adaptive([])))
        self.report=dict(schema=1,features=list(FEATURES),target='left_win',weights=[.02]*len(FEATURES),brier=.2,baseline=.25)
        d=dict(name='Rival',cards=dict(Counter(c.id for c in self.b)),energy_types=['water'])
        with patch('monte_carlo.load_compiled_deck',return_value=self.b):
            self.policy=rollout_policy(self.base,dict(decks=[d]),[],self.report)

    def test_public_sampling_invariance(self):
        b=AuditedBattle(self.a,self.b,('water',),('water',),seed=11,force_first=0)
        b.begin_turn()
        pilot=make_agent({},self.policy)
        seed=_seed(b,0);a,c=_hypotheses(b,0,pilot.pool)
        self.assertTrue(c)
        sim=sampled_battle(b,0,a,c,seed)
        before=public_state(b),b.rng.getstate()
        # Different invisible identities, order, roster and RNG must lead to
        # identical hypothetical zones when visible sizes are unchanged.
        other=b.players[1]
        other.hand=[replace(x,id='hidden-hand-'+str(i)) for i,x in enumerate(other.hand)]
        other.deck=[replace(x,id='hidden-draw-'+str(i)) for i,x in enumerate(other.deck)]
        other.starting_roster=()
        b.players[0].deck.reverse()
        self.assertEqual(seed,_seed(b,0))
        a2,c2=_hypotheses(b,0,pilot.pool)
        sim2=sampled_battle(b,0,a2,c2,seed)
        self.assertEqual(sim.players,sim2.players)
        self.assertEqual(sim.rng.getstate(),sim2.rng.getstate())
        self.assertEqual(before,(public_state(b),b.rng.getstate()))
        self.assertEqual(continuation(deepcopy(sim),0,'retreat',None,{},self.report['weights'],2),
                         continuation(deepcopy(sim2),0,'retreat',None,{},self.report['weights'],2))

    def test_no_matching_hypothesis_falls_back(self):
        b=AuditedBattle(self.a,self.b,('water',),('water',),seed=3,force_first=0)
        b.begin_turn()
        pilot=make_agent({},self.policy)
        own,hypotheses=_hypotheses(b,0,())
        self.assertFalse(hypotheses)
        self.assertNotEqual(policy_id(self.policy),policy_id(self.base))
        self.assertEqual(describe(self.policy)['rollout_reference'],policy_id(self.base))

    def test_deterministic_bounded_games(self):
        args=dict(games=16,seed=42000000,keep_replay=False,collect_details=False,collect_outcomes=True,agent_mode='strategic',agent_factories=factories(versus(self.policy,None)))
        x=run_technical_batch(self.a,self.b,('water',),('water',),**args)
        y=run_technical_batch(self.a,self.b,('water',),('water',),**args)
        self.assertFalse(x['failed'] or y['failed'],x['errors'])
        self.assertEqual(x['round_outcomes'],y['round_outcomes'])
        self.assertEqual(x['pilot_counts'],y['pilot_counts'])
        t=x['pilot_counts']['left']
        self.assertGreater(t.get('rollout_searches',0),0)
        self.assertLessEqual(t['rollout_searches'],16*MAX_SEARCHES)
        self.assertLessEqual(t['rollout_pairs'],t['rollout_searches']*SAMPLES)

    def test_compare_reference(self):
        get,core,base,opt,rivals=EvolutionTests().setup_data()
        with patch('sequence_benchmark._compiler',return_value=get):
            result=benchmark(base,{'focus':2},['water'],['focus'],core,core,rivals,
                             policies=[self.policy,self.base],seed=21,games=32,workers=1,objective='competitive')
        c=result['rollout_comparison']
        self.assertTrue(c['paired'])
        self.assertEqual(c['delta'],-result['rows'][1]['comparison']['delta'])
