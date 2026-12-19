import unittest
from unittest.mock import patch
from collections import Counter
from copy import deepcopy
from dataclasses import replace
from battle_engine import Battle,Card,Attack,InPlay
from test_ablation_v09211 import varied
from test_match_diagnostics import deck
from action_adaptive import fit_adaptive
from deck_pilot import planner_from_adaptive,factories,versus,describe
from self_play import entry,make_agent,policy_id
from training_agent import Profile
from opening_model import FEATURES as OPEN_FEATURES
from turn_combo import fast_draw_policy,_advance,_public_preview
from development_model import integrated_policy
from position_value import FEATURES as VALUE_FEATURES
from monte_carlo import rollout_policy
from strategic_sequence import FEATURES,plans,eligible,strategic_policy,fit,collect_case,SAMPLES
from batch_runner import run_technical_batch

class StrategicSequenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.a=varied();cls.b=deck('rival')
        planner=planner_from_adaptive(entry('base',Profile(energy=True,mobility=True).export(),fit_adaptive([])))
        opening=dict(schema=1,features=list(OPEN_FEATURES),weights=[.01]*len(OPEN_FEATURES),cutoff=.01,reference_id=policy_id(fast_draw_policy(planner)))
        cls.base=integrated_policy(planner,opening)
        value=dict(schema=1,features=list(VALUE_FEATURES),target='left_win',weights=[.02]*len(VALUE_FEATURES),brier=.2,baseline=.25)
        roster=dict(name='Rival',cards=dict(Counter(c.id for c in cls.b)),energy_types=['water'])
        with patch('monte_carlo.load_compiled_deck',return_value=cls.b):
            cls.belief=rollout_policy(planner,dict(decks=[roster]),[],value)['rollout']
        cls.gate=dict(schema=1,features=list(FEATURES),reference_id=policy_id(cls.base),weights=[0.]*len(FEATURES),cutoff=None,search_floor=-1.)
    def board(self):
        b=Battle(self.a,self.b,seed=17,force_first=0);b.current=0;b.turn=4;b._in_turn=True
        p,f=b.players
        p.active=InPlay(Card('a','A','pokemon',hp=100,points=1,retreat=1,element='water',attacks=(Attack('Hit',('water','water'),20),)),energy=['water'],damage=80)
        p.bench=[InPlay(Card('z','Z','pokemon',hp=120,points=1,element='water',attacks=(Attack('Hit',('water',),90),)))]
        p.hand=[Card('c','Cyrus','supporter',effect='cyrus'),Card('p','Potion','item',effect='potion')]
        p.zone_energy='water';p.zone_next='water';p.energy_used=False;p.supporter_used=False;p.retreated=False
        f.active=InPlay(Card('f','F','pokemon',hp=120,points=1,element='water',attacks=(Attack('Hit',('water',),40),)),energy=['water'])
        f.bench=[InPlay(Card('fb','FB','pokemon',hp=100,points=1,element='water',attacks=(Attack('Hit',('water',),20),)),damage=20)]
        return b,p,f
    def test_public_sequences_and_legality(self):
        b,p,f=self.board();a=make_agent({},self.base);a._context_battle=b
        snapshot=deepcopy(b.players);seed=b.rng.getstate()
        opts=plans(a,b);self.assertTrue(opts)
        self.assertEqual(b.players,snapshot);self.assertEqual(b.rng.getstate(),seed)
        for opt in opts:
            self.assertIn(len(opt.actions),(2,3));self.assertEqual(len(opt.features),len(FEATURES))
            v=_public_preview(b)
            for action in opt.actions:
                v=_advance(v,action);self.assertIsNotNone(v)
        f.hand=[replace(c,id='hidden') for c in f.hand];f.deck.reverse();f.starting_roster=();f.zone_next='secret';p.deck.reverse();b.rng.random()
        self.assertEqual(opts,plans(a,b))
    def test_proof_guard(self):
        b,p,f=self.board();p.points=2
        self.assertFalse(eligible(b));self.assertEqual(plans(make_agent({},self.base),b),[])
    def test_model_identity_and_invalid(self):
        policy=strategic_policy(self.base,self.gate,self.belief,'guided')
        self.assertNotEqual(policy_id(policy),policy_id(self.base))
        self.assertEqual(describe(policy)['strategic_sequence_reference'],policy_id(self.base))
        self.assertIsNotNone(make_agent({},policy))
        with self.assertRaises(ValueError):strategic_policy(self.base,dict(self.gate,reference_id='wrong'),self.belief)
        with self.assertRaises(ValueError):strategic_policy(self.base,dict(self.gate,search_floor=float('nan')),self.belief,'guided')
    def test_replay_and_sample_weights(self):
        result,n=collect_case(self.a,self.b,('water',),('water',),{},self.base,15470,0)
        if result:self.assertEqual(n,2+len(result['alternatives']))
        else:self.assertEqual(n,1)
        empty=fit([],policy_id(self.base));self.assertIsNone(empty['cutoff'])
        cases=[dict(seed=1,alternatives=[dict(features=[0.]*(len(FEATURES)-1)+[1.],delta=-1,sample_deltas=[1,1])])]
        fit(cases,policy_id(self.base))
        with self.assertRaises(ValueError):fit([dict(seed=1,alternatives=[dict(features=[0.]*len(FEATURES),delta=1,sample_deltas=[1])])],policy_id(self.base))
    def test_bounded_deterministic_and_disabled(self):
        args=dict(games=16,seed=42000000,keep_replay=False,collect_details=False,collect_outcomes=True,agent_mode='strategic')
        def run(p):
            out=run_technical_batch(self.a,self.b,('water',),('water',),agent_factories=factories(versus(p,None)),**args)
            self.assertFalse(out['failed'],out['errors']);return out
        guided=strategic_policy(self.base,self.gate,self.belief,'guided')
        x=run(guided);y=run(guided)
        self.assertEqual(x['round_outcomes'],y['round_outcomes']);self.assertEqual(x['pilot_counts'],y['pilot_counts'])
        t=x['pilot_counts']['left'];self.assertLessEqual(t.get('strategic_plan_searches',0),16)
        self.assertLessEqual(t.get('strategic_plan_pairs',0),t.get('strategic_plan_searches',0)*SAMPLES)
        ref=run(self.base);disabled=run(strategic_policy(self.base,self.gate,self.belief,'learned'))
        self.assertEqual(ref['round_outcomes'],disabled['round_outcomes'])
    def test_paired_reference(self):
        from test_evolution_v0919 import EvolutionTests
        from sequence_benchmark import benchmark
        get,core,cards,opt,rivals=EvolutionTests().setup_data()
        candidate=strategic_policy(self.base,self.gate,self.belief,'learned')
        with patch('sequence_benchmark._compiler',return_value=get):
            r=benchmark(cards,{'focus':2},['water'],['focus'],core,core,rivals,policies=[self.base,candidate],seed=3101,games=32,workers=1,objective='competitive')
        c=r['development_comparison'][candidate['name']]
        self.assertEqual(c['reference'],self.base['name']);self.assertEqual(c['delta'],0.)
if __name__=='__main__':unittest.main()
