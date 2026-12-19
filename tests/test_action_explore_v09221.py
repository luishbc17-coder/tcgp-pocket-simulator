import json
import unittest
from unittest.mock import patch
from collections import Counter
from dataclasses import replace
from battle_engine import Card,Attack,InPlay
from battle_audit import AuditedBattle
from batch_runner import run_technical_batch
from training_agent import Profile,TrainingPilot
from action_learning import fit,FEATURES,validate_model
from action_explore import collect_active,fit_active,preference,grouped,ExplorationPilot,supporter_options,TRAINER_FEATURES
from action_lab import learn,read_memory
from training_center import signature,parse_imports
from training_memory import compressed,read_json
from test_training_v09212 import fixtures
from test_ablation_v09211 import varied
from test_match_diagnostics import deck
from test_action_learning_v0922 import example

class ActiveExplorationTests(unittest.TestCase):
    def setUp(self):self.p=Profile(mobility=True,energy=True,margin=16,damage_guard=0,trainer=True)
    def test_retreat_distinct_equal_copies(self):
        b=AuditedBattle(deck('a'),deck('b'),seed=7,force_first=0);b.begin_turn();p=b.players[0]
        p.active=InPlay(Card('x','X','pokemon',hp=80,element='water',retreat=1),energy=['water'])
        a=InPlay(Card('y','Y','pokemon',hp=80,element='water'));c=replace(a)
        self.assertEqual(a,c);self.assertIsNot(a,c);p.bench=[a,c];b.retreat(c)
        self.assertIs(p.active,c);self.assertIs(p.bench[0],a);self.assertEqual(len({id(x) for x in p.all_in_play()}),3)
    def test_multibranch_repeated_exact_prefix(self):
        a,b=varied(),deck('b',('water',),40)
        control=run_technical_batch(a,b,('water',),('water',),games=16,seed=81,keep_replay=False,collect_details=False,collect_outcomes=True,agent_modes=('strategic','strategic'),agent_factories=(lambda l:TrainingPilot(l,self.p,record=False),None))
        audits=[]
        for k in ('energy','retreat','supporter'):
            for i in range(16):
                x=collect_active(a,b,('water',),('water',),{},81,i,self.p,kind_filter=k,max_alternatives=3,repetitions=2)
                self.assertIn(x['status'],('verified','no_eligible_choice'),x);self.assertEqual(x['actual'],control['round_outcomes'][i]);self.assertLessEqual(x['runs_attempted'],8)
                for c in x['branches']:
                    self.assertTrue(c['verified']);self.assertEqual(len(c['continuations']),2);self.assertIsNone(c['continuations'][0]['rng_seed']);self.assertIsNotNone(c['continuations'][1]['rng_seed']);self.assertNotIn('_snapshot',c)
                audits.append(x)
        self.assertTrue(any(len(x['branches'])>1 for x in audits));self.assertTrue(any(x.get('decision')=='supporter' for x in audits));self.assertTrue(any(preference(c) for x in audits for c in x['branches']))
        print('Active exploration:',Counter(x['status'] for x in audits),'branches',sum(len(x['branches']) for x in audits),'labels',sum(preference(c) is not None for x in audits for c in x['branches']),'games',sum(x['runs_attempted'] for x in audits))
    def test_repetition_disagreement_and_group_weight(self):
        a=example(1);b=dict(a,alternative_index=2,feature_difference=[0.,1.]+[0.]*(len(FEATURES)-2));c=dict(a,continuations=[{'actual':'left','counterfactual':'right'},{'actual':'right','counterfactual':'left'}])
        self.assertIsNone(preference(c));g=grouped([a,b,a],'retreat');self.assertEqual(len(g),1);self.assertEqual(len(next(iter(g.values()))),2)
        m=fit_active([a,b,a]);self.assertEqual(m['heads']['retreat']['n'],1);self.assertEqual(m['heads']['retreat']['pairs'],2)
    def test_cv_deck_disjoint_and_threshold(self):
        labels=[example(i,'energy',deck=d,rival=r) for d,r in [('a','b'),('c','d'),('e','f')] for i in range(20)]
        model=fit_active(labels);h=model['heads']['energy'];self.assertEqual(h['n'],60);self.assertEqual(len(h['deck_cv']),3);self.assertTrue(all(x['train_games']==40 and x['test_games']==20 for x in h['deck_cv']));self.assertTrue(h['calibration_supported'])
        self.assertEqual(model['trainer_features'],list(TRAINER_FEATURES));self.assertEqual(validate_model(fit([]))['schema'],1)
    def test_supporter_options_and_override(self):
        b=AuditedBattle(deck('a'),deck('b'),seed=7,force_first=0);b.begin_turn();p,q=b.players
        p.hand=[Card('r','Research','supporter',effect='research'),Card('c','Copycat','supporter',effect='copycat'),Card('i','Irida','supporter',effect='irida')]
        p.active.energy=['water'];p.active.damage=20
        opts=supporter_options(b,p);self.assertEqual({x.effect for x in opts if x},{'research','copycat','irida'})
        model=fit_active([]);model['heads']['supporter'].update(n=20,weights=[0.,10.]+[0.]*(len(FEATURES)-2),threshold=.65)
        ai=ExplorationPilot({},self.p,model);self.assertIs(ai._supporter_decision(b,None),p.hand[0]);self.assertEqual(ai.action_counts['supporter_overrides'],1)
        p.trainer_locked=True;self.assertEqual(supporter_options(b,p),[]);self.assertIsNone(ai._supporter_decision(b,None))
    def test_empty_active_model_fallback(self):
        a,b=varied(),deck('b',('water',),40);kw=dict(games=16,seed=81,keep_replay=False,collect_details=False,collect_outcomes=True,agent_modes=('strategic','strategic'))
        x=run_technical_batch(a,b,('water',),('water',),agent_factories=(lambda l:TrainingPilot(l,self.p,record=False),None),**kw)
        y=run_technical_batch(a,b,('water',),('water',),agent_factories=(lambda l:ExplorationPilot(l,self.p,fit_active([])),None),**kw)
        self.assertEqual(x['round_outcomes'],y['round_outcomes']);self.assertEqual(y['failed'],0)
    def test_full_ablation_and_memory_archive(self):
        ds,rosters=fixtures();a,b,c,d=map(signature,ds);old=fit([example(i,'energy',deck=a,rival=b) for i in range(20)])
        prior=[example(i,'energy',deck=a,rival=b) for i in range(20)]+[dict(example(i+20,'retreat',deck=c,rival=d),id='hold'+str(i)) for i in range(20)]
        obs=[dict(id='old',state={},alternatives=[],deck=a,rival=b)]
        m=dict(kind='pilot_training_memory',version='0.9.22',profile=self.p.export(),decks=ds[:2],situations=obs,used_seed_blocks=[],evidence=[],champions=[],action_labels=prior,action_model=old,action_model_profile=self.p.export())
        with patch('action_lab.load_compiled_deck',side_effect=lambda x,g:rosters[x['name']]):
            r=learn(m,ds[:2],ds[2:],[],seed=81,historical_cases=0,fresh_per_deck=12,games=8,explore=True,max_alternatives=2,repetitions=2,ablation=True)
        self.assertEqual(r['prior_labels_eligible'],20);self.assertEqual(r['holdout']['completed'],96,r['holdout']['errors']);self.assertEqual(r['champion_holdout']['completed'],96,r['champion_holdout']['errors']);self.assertNotIn('error',r['case_status']);self.assertEqual(len(r['holdout']['screens']),6)
        self.assertLessEqual(r['total_games_attempted'],r['max_games']);self.assertEqual(r['memory']['situations'],obs);self.assertEqual(r['memory']['action_model_archive'][0]['model'],old)
        self.assertTrue(set(x['id'] for x in prior)<=set(x['id'] for x in r['memory']['action_labels']))
        loaded=read_memory(read_json(compressed(r['memory'])));self.assertEqual(loaded['action_model'],r['model']);imp=parse_imports([loaded]);self.assertEqual(imp['action_package']['action_model_archive'],loaded['action_model_archive'])
        for name,counts in r['holdout']['action_counts_by_policy'].items():
            if name.endswith('_only'):self.assertTrue(all(k.startswith(name.removesuffix('_only')+'_') for k in counts))
        print('Integrated active pipeline:',r['case_status'],r['exploration'],'games',r['total_games_attempted'],'max',r['max_games'])
if __name__=='__main__':unittest.main()
