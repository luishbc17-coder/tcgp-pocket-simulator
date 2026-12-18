import unittest
from unittest.mock import patch
import test_pilot_v0921 as pilot
import test_evolution_v0919 as evolution
from action_adaptive import fit_adaptive
from deck_pilot import planner_from_adaptive
from self_play import entry,make_agent,policy_id
from position_value import FEATURES
from value_policy import position_policy
from sequence_benchmark import benchmark
from training_agent import Profile,public_state


class ValueTests(unittest.TestCase):
    def setUp(self):
        self.base=planner_from_adaptive(entry('adaptativa',Profile(energy=True,mobility=True).export(),fit_adaptive([])))
        self.report=dict(schema=1,features=list(FEATURES),target='left_win',weights=[.1]*len(FEATURES),brier=.2,baseline=.25)
        self.policy=position_policy(self.base,self.report)

    def test_identity_and_guard(self):
        self.assertNotEqual(policy_id(self.base),policy_id(self.policy))
        self.assertNotEqual(policy_id(self.policy),policy_id(position_policy(self.base,dict(self.report,weights=[0]*len(FEATURES)))))
        for update in [dict(brier=.3),dict(features=[]),dict(weights=[float('nan')]*len(FEATURES))]:
            with self.assertRaises(ValueError):position_policy(self.base,dict(self.report,**update))

    def test_public_preview(self):
        b,p,_=pilot.PilotTests().fixture()
        b.turn=2;p.energy_used=False;p.bench[0].energy=[]
        ai=make_agent({},self.policy)
        before=public_state(b),b.rng.getstate()
        plans=ai._plans(b,1)
        self.assertTrue(plans and all('position_value' in x for x in plans))
        b.players[1].hand.clear();b.players[1].deck.clear()
        self.assertEqual(plans,ai._plans(b,1))
        self.assertEqual(before,(public_state(b),b.rng.getstate()))

    def test_pair(self):
        get,core,base,opt,rivals=evolution.EvolutionTests().setup_data()
        with patch('sequence_benchmark._compiler',return_value=get):
            r=benchmark(base,{'focus':2},['water'],['focus'],core,core,rivals,
                        policies=[self.policy,self.base],seed=21,games=32,workers=1,objective='competitive')
        self.assertTrue(r['position_comparison']['paired'])
        self.assertEqual(r['position_comparison']['delta'],-r['rows'][1]['comparison']['delta'])
