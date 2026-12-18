import unittest
from unittest.mock import patch
from collections import Counter
from dataclasses import replace
from random import Random
from battle_audit import AuditedBattle
from batch_runner import run_technical_batch
from training_agent import TrainingPilot,Profile
from action_learning import fit,validate_model,ActionPilot,FEATURES,MIN_LABELS,vector,legal
from action_replay import collect_pair
from action_lab import learn,benchmark,_historical,read_memory
from training_memory import read_json,compressed
from training_center import signature,parse_imports
from test_training_v09212 import fixtures
from test_ablation_v09211 import varied
from test_match_diagnostics import deck


def example(i,kind='retreat',winning=True,deck='a',rival='b'):
    return dict(id=str(i),deck=deck,rival=rival,seed=i,status='verified',verified=True,decision=kind,feature_schema=1,feature_difference=[1.]+[0.]*(len(FEATURES)-1),actual='left' if winning else 'right',counterfactual='right' if winning else 'left')

class ActionLearningTests(unittest.TestCase):
    def setUp(self):self.p=Profile(mobility=True,energy=True,margin=16,damage_guard=0)
    def test_pairwise_direction_and_dedup(self):
        a=[example(i) for i in range(20)];m=fit(a+a)
        self.assertEqual(m['heads']['retreat']['n'],20);self.assertGreater(m['heads']['retreat']['weights'][0],0)
        self.assertLess(fit([example(i,winning=False) for i in range(20)])['heads']['retreat']['weights'][0],0)
        self.assertEqual(m['heads']['energy']['n'],0)
    def test_no_observation_labels_or_unverified(self):
        x=example(0);a=[dict(x,status='error'),dict(x,actual='left',counterfactual='left'),dict(x,feature_schema=0),dict(x,feature_difference=[float('nan')]*len(FEATURES))]
        self.assertEqual(fit(a)['heads']['retreat']['n'],0)
        with self.assertRaises(ValueError):validate_model(dict(fit([]),features=['bad']))
    def test_actual_replay_reproduces_original_and_prefix(self):
        a,b=varied(),deck('b',('water',),40)
        r=run_technical_batch(a,b,('water',),('water',),games=16,seed=81,keep_replay=False,collect_details=False,collect_outcomes=True,agent_modes=('strategic','strategic'),agent_factories=(lambda l:TrainingPilot(l,self.p,record=False),None))
        labels=[]
        for i in range(16):
            c=collect_pair(a,b,('water',),('water',),{},81,i,self.p)
            self.assertIn(c['status'],('verified','no_divergent_choice'),c)
            self.assertEqual(c['actual'],r['round_outcomes'][i]);self.assertLessEqual(c['runs_attempted'],2)
            if c['status']=='verified':
                self.assertTrue(c['verified']);self.assertEqual(len(c['feature_difference']),len(FEATURES));self.assertNotIn('_snapshot',c)
                labels.append(c)
        self.assertTrue(any(c['actual']!=c['counterfactual'] for c in labels))
        print('Verified replay cases:',len(labels),'changed outcomes:',sum(c['actual']!=c['counterfactual'] for c in labels))
    def test_empty_model_is_exact_champion(self):
        a,b=varied(),deck('b',('water',),40)
        kw=dict(games=16,seed=81,keep_replay=False,collect_details=False,collect_outcomes=True,agent_modes=('strategic','strategic'))
        x=run_technical_batch(a,b,('water',),('water',),agent_factories=(lambda l:TrainingPilot(l,self.p,record=False),None),**kw)
        y=run_technical_batch(a,b,('water',),('water',),agent_factories=(lambda l:ActionPilot(l,self.p,fit([])),None),**kw)
        self.assertEqual(x['round_outcomes'],y['round_outcomes']);self.assertEqual(y['failed'],0)
    def test_learned_policy_can_override(self):
        # Deliberately constructed preference for historical alternative, not a measured gain.
        a,b=varied(),deck('b',('water',),40)
        m=fit([]);m['heads']['energy'].update(n=20,weights=[0.]*len(FEATURES));m['heads']['retreat'].update(n=20,weights=[-10.]+[0.]*(len(FEATURES)-1))
        r=run_technical_batch(a,b,('water',),('water',),games=32,seed=81,keep_replay=False,collect_details=False,collect_outcomes=True,agent_modes=('strategic','strategic'),agent_factories=(lambda l:ActionPilot(l,self.p,m),None))
        self.assertEqual(r['failed'],0,r['errors']);self.assertGreater(r['pilot_counts']['left'].get('retreat_compared',0),0)
    def test_historical_sampling_excludes_holdout(self):
        ds,_=fixtures();a,b,c=map(signature,ds[:3])
        def s(i,d,r):return dict(id=str(i),deck=d,rival=r,seed=i,profile=self.p.export(),rival_mode='strategic',decision='energy_projection',alternatives_total=2,outcome='left')
        m=dict(used_seed_blocks=[[0,99]],situations=[s(i,a,b) for i in range(10)]+[s(12,a,c)])
        cases=_historical(m,{a,b},20,Random(1));self.assertEqual(len(cases),10);self.assertTrue(all(x[0]==a and x[1]==b for x in cases))
    def test_full_pipeline_preserves_memory_and_no_holdout_fit(self):
        ds,rosters=fixtures();a,b,c,d=map(signature,ds)
        obs=dict(id='old',state={},alternatives=[],deck=a,rival=b)
        prior=[example(i,'energy',deck=a,rival=b) for i in range(20)]+[dict(example(i+20,'retreat',deck=c,rival=d),id='hold'+str(i)) for i in range(20)]
        m=dict(kind='pilot_training_memory',version='0.9.21.3',profile=self.p.export(),decks=ds[:2],situations=[obs],used_seed_blocks=[],evidence=[{'old':True}],champions=[],counterfactual_labels=[],action_labels=prior)
        with patch('action_lab.load_compiled_deck',side_effect=lambda x,g:rosters[x['name']]):
            r=learn(m,ds[:2],ds[2:],[],seed=81,historical_cases=0,fresh_per_deck=8,games=8)
            self.assertEqual(r['prior_labels_eligible'],20);self.assertEqual(r['holdout']['completed'],48,r['holdout']['errors']);self.assertEqual(r['champion_holdout']['completed'],48)
            self.assertTrue(r['holdout']['comparisons']['learned_vs_champion']['paired']);self.assertEqual(r['memory']['situations'],[obs]);self.assertEqual(r['memory']['evidence'],m['evidence'])
            self.assertEqual(read_memory(read_json(compressed(r['memory'])))['action_model'],r['model'])
            imp=parse_imports([r['memory']]);self.assertEqual(imp['action_package']['action_model'],r['model']);self.assertEqual(len(imp['action_labels']),len(r['memory']['action_labels']))
            with self.assertRaisesRegex(ValueError,'sobrepõe'):learn(r['memory'],ds[:2],ds[2:],[],seed=81,historical_cases=0,fresh_per_deck=8,games=8)
            k=benchmark(r['memory'],ds[0],ds[1:2],[],games=8,seed=999999);self.assertEqual(k['completed'],24,k['errors'])
        print('Action pipeline:',r['counterfactual_games_attempted'],r['case_status'],r['model_status'],'96 holdout + 24 benchmark games')

if __name__=='__main__':unittest.main()
