import json
import unittest
from dataclasses import replace
from unittest.mock import patch
from collections import Counter
from battle_engine import Card,Attack
from batch_runner import run_technical_batch
from training_agent import Profile,CONTROL,TrainingPilot
from training_center import train,parse_imports
from test_match_diagnostics import deck
from test_ablation_v09211 import varied


def fixtures():
    rosters=[varied(),deck('b',('water',),40),deck('c',('water',),50),deck('d',('water',),60)]
    payloads=[dict(name=n,cards=dict(Counter(c.id for c in r)),energy_types=['water']) for n,r in zip('ABCD',rosters)]
    return payloads,dict(zip('ABCD',rosters))

class TrainingTests(unittest.TestCase):
    def test_guard_preserves_attack(self):
        ai=TrainingPilot(profile=Profile(margin=16,damage_guard=.8))
        stay=dict(index=0,finish=False,score=30,damage=80)
        weak=dict(index=1,finish=False,score=150,damage=0)
        strong=dict(index=2,finish=False,score=70,damage=90)
        self.assertIs(ai._best_route([stay,weak]),stay)
        self.assertIs(ai._best_route([stay,weak,strong]),strong)
        self.assertIs(ai._best_route([stay,dict(weak,finish=True)] )['finish'],True)
        self.assertIs(ai._best_route([dict(stay,finish=True),weak])['index'],0)
    def test_profile_validation(self):
        for kwargs in ({'margin':0},{'damage_guard':float('nan')},{'energy':'yes'},{'cost_weight':100}):
            with self.assertRaises(ValueError):Profile(**kwargs)
    def test_factory_default_equivalent(self):
        a,b=varied(),deck('b',('water',),40)
        kw=dict(games=12,seed=81,keep_replay=False,collect_details=False,collect_outcomes=True,agent_modes=('strategic','strategic'))
        x=run_technical_batch(a,b,('water',),('water',),**kw)
        y=run_technical_batch(a,b,('water',),('water',),agent_factories=(lambda l:TrainingPilot(l,CONTROL),None),**kw)
        self.assertEqual(x['round_outcomes'],y['round_outcomes'])
    def test_training_actual_and_memory(self):
        ds,rosters=fixtures()
        with patch('training_center.load_compiled_deck',side_effect=lambda d,g:rosters[d['name']]):
            r=train(ds[:2],ds[2:],[],games=8,generations=2,seed=81,situation_limit=50)
            self.assertEqual(r['completed'],160,r['errors'])
            self.assertEqual(r['configured'],r['charged']);self.assertEqual(len(r['generations']),2)
            self.assertEqual(len(r['generations'][0]['candidates']),4)
            self.assertEqual(r['holdout']['comparison']['games'],16)
            self.assertTrue(r['holdout']['comparison']['paired'])
            self.assertGreater(r['situations_new'],0);self.assertLessEqual(r['situations_saved'],50)
            self.assertEqual(r['selected'],r['generations'][-1]['best_experimental'])
            saved=r['memory'];imp=parse_imports([saved,saved]);self.assertEqual(len(imp['situations']),r['situations_saved'])
            self.assertEqual(len(imp['decks']),4);self.assertTrue(imp['profiles'])
            self.assertTrue(all(s['seed']<r['holdout']['seed'] for s in saved['situations']))
            self.assertTrue(all('hand' in s['state'] and 'opponent_hand' not in s['state'] for s in saved['situations']))
            with self.assertRaisesRegex(ValueError,'sobrepõe'):
                train(ds[:2],ds[2:],[],games=8,generations=1,seed=81,imports=imp)
            next_=train(ds[:2],ds[2:],[],games=4,generations=1,seed=500081,situation_limit=100,imports=imp)
            self.assertEqual(next_['completed'],48);self.assertEqual(next_['situations_imported'],r['situations_saved']);self.assertIn(r['selected'],next_['initial_profiles'])
        json.dumps(r);json.dumps(next_)
        print('Training synthetic:',r['completed'],r['situations_saved'],r['holdout']['status'],'resume',next_['completed'])
    def test_holdout_disjoint(self):
        ds,_=fixtures()
        with self.assertRaisesRegex(ValueError,'compartilhadas'):
            train(ds[:2],ds[1:3],[],games=4)
    def test_ablation_import_directs_start(self):
        ds,_=fixtures()
        r=dict(kind='pilot_factorial_ablation',deck=ds[0],opponents={'B':ds[1]},factorial_effects={'M':-.03,'E':-.02},screens={'000':{'rivals':[{'round_seed':81,'played':4}]}},replay_cases=[{'verified':True,'decision_counterfactual':{'status':'verified','actual':'right','counterfactual':'left','decision':'retreat'}}])
        imp=parse_imports([r,r]);self.assertEqual(len(imp['evidence']),1);self.assertEqual(imp['seed_blocks'],[(81,84)])
        self.assertEqual(len(imp['decks']),2);self.assertEqual(imp['profiles'][0].damage_guard,1.);self.assertEqual(imp['evidence'][0]['reversed_cases'],{'retreat':1})

if __name__=='__main__':unittest.main()
