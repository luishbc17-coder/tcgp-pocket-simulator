import unittest
from copy import deepcopy
from unittest.mock import patch
from dataclasses import replace
from battle_engine import Card
from action_learning import FEATURES
from action_adaptive import fit_adaptive
from action_execution import resources
from action_explore import preference
from archetype_policy import family_key,fit_specialists,specialist_policy
from expert_collect import merge_collected
from deck_pilot import planner_from_adaptive,factories,versus
from self_play import entry,make_agent,policy_id
from batch_runner import run_technical_batch
from training_agent import Profile
from training_center import signature
from test_match_diagnostics import deck
from test_ablation_v09211 import varied
from test_action_learning_v0922 import example
from test_evolution_v0919 import EvolutionTests
from sequence_benchmark import benchmark

class ArchetypeTests(unittest.TestCase):
    def setUp(self):
        self.roster=varied()
        self.profile=Profile(energy=True,mobility=True,trainer=True)
        self.base=planner_from_adaptive(entry('Adaptativa',self.profile.export(),fit_adaptive([])))

    def test_family(self):
        roster=list(self.roster)
        i=next(i for i,c in enumerate(roster) if c.kind!='pokemon')
        f=family_key(roster,['water'])
        roster[i]=replace(roster[i],id='other_trainer')
        self.assertEqual(f,family_key(roster,['water']))
        self.assertEqual(f,family_key(roster[::-1],['water']))
        self.assertNotEqual(f,family_key(roster,['fire']))

    def test_fallback_and_cache_identity(self):
        f=family_key(self.roster,['water'])
        h=deepcopy(self.base['model']['heads']['energy'])
        h.update(n=50)
        h['adaptive']['cutoff']=.1
        named=specialist_policy(self.base,dict(schema=1,families={f:{'energy':h}}))
        self.assertNotEqual(policy_id(named),policy_id(self.base))
        kwargs=dict(games=8,seed=51000000,keep_replay=False,collect_details=False,collect_outcomes=True,agent_mode='strategic')
        # An unseen recipe must have identical outcomes under the specialist and general pilot.
        a=deck('unseen');b=deck('rival')
        old=run_technical_batch(a,b,('water',),('water',),agent_factories=factories(versus(self.base,None)),**kwargs)
        new=run_technical_batch(a,b,('water',),('water',),agent_factories=factories(versus(named,None)),**kwargs)
        self.assertFalse(old['failed'] or new['failed'], new['errors'])
        self.assertEqual(old['round_outcomes'],new['round_outcomes'])
        self.assertEqual(new['pilot_counts']['left']['specialist_fallback_games'],8)
        hit=run_technical_batch(self.roster,b,('water',),('water',),agent_factories=factories(versus(named,None)),**kwargs)
        self.assertFalse(hit['failed'],hit['errors'])
        self.assertEqual(hit['pilot_counts']['left']['specialist_energy_games'],8)
        self.assertIsNone(self.base['model']['heads']['energy']['adaptive']['cutoff'])

    def test_specialist_calibration_seed_groups(self):
        from collections import Counter
        d=dict(name='Fixture',cards=dict(Counter(c.id for c in self.roster)),energy_types=['water'])
        dl=signature(d)
        labels=[example(i,'energy',deck=dl,rival='other') for i in range(240)]
        with patch('archetype_policy.load_compiled_deck',return_value=self.roster):
            result=fit_specialists(dict(decks=[d],action_labels=labels),[],self.base)
        row=next(r for r in result['report'] if r['decision']=='energy')
        self.assertEqual(row['train_games']+row['calibration_games'],240)
        self.assertTrue(row['enabled'])
        self.assertTrue(row['lower']>.5)

    def test_merge_and_reuse_guard(self):
        m=dict(kind='pilot_training_memory',version='0.9.23.2',decks=[],profile=self.profile.export(),
               situations=[],used_seed_blocks=[],action_labels=[])
        label=example(10,'energy')
        r=dict(blocks=[[10,19]],decks=[],labels=[label])
        self.assertTrue(preference(label))
        out=merge_collected(m,r)
        self.assertEqual(len(m['action_labels']),0)
        self.assertEqual(len(out['action_labels']),1)
        with self.assertRaises(ValueError):merge_collected(out,r)

    def test_compare_specialist(self):
        get,core,base,opt,rivals=EvolutionTests().setup_data()
        spec=specialist_policy(self.base,dict(schema=1,families={}))
        with patch('sequence_benchmark._compiler',return_value=get):
            r=benchmark(base,{'focus':2},['water'],['focus'],core,core,rivals,
                        policies=[spec,self.base],seed=21,games=32,workers=1,objective='competitive')
        self.assertTrue(r['specialist_comparison']['paired'])
        self.assertEqual(r['specialist_comparison']['delta'],0)
