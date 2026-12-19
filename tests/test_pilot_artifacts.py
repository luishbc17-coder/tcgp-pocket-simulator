import json
import unittest
from action_adaptive import fit_adaptive
from deck_pilot import describe,factories,versus,planner_from_adaptive
from opening_model import FEATURES
from self_play import entry,policy_id
from training_agent import Profile
from turn_combo import fast_draw_policy
from pilot_artifacts import load_pilot_artifact


def artifact():
    planner=planner_from_adaptive(entry('Adaptativa',Profile().export(),fit_adaptive([])))
    opening=dict(schema=1,features=list(FEATURES),weights=[0.0]*len(FEATURES),
                 cutoff=.5,reference_id=policy_id(fast_draw_policy(planner)))
    return dict(schema=1,planner_reference=planner,opening=opening,development=None)


class FrozenPilotTests(unittest.TestCase):
    def test_exact_reference_and_factories(self):
        data=artifact()
        result=load_pilot_artifact(json.dumps(data).encode())
        base,integrated=result['standard'].values()
        self.assertEqual(policy_id(base),policy_id(data['planner_reference']))
        self.assertEqual(integrated['opening'],data['opening'])
        self.assertFalse(result['development_enabled'])
        self.assertFalse(result['experimental'])
        self.assertIsNotNone(factories(integrated)[0]({}))
        self.assertNotEqual(describe(versus(integrated,None))['id'],describe(integrated)['id'])
        changed=artifact();changed['opening']['cutoff']=.6
        other=list(load_pilot_artifact(json.dumps(changed).encode())['standard'].values())[-1]
        self.assertNotEqual(policy_id(other),policy_id(integrated))

    def test_mismatched_reference_rejected(self):
        data=artifact();data['opening']['reference_id']='wrong'
        with self.assertRaises(ValueError):load_pilot_artifact(json.dumps(data).encode())

    def test_inactive_dev_and_unexpected_planner_fields(self):
        data=artifact();data['development']={'cutoff':None}
        result=load_pilot_artifact(json.dumps(data).encode())
        self.assertFalse(result['development_enabled'])
        data['planner_reference']['archetype_strategy']={}
        with self.assertRaises(ValueError):load_pilot_artifact(json.dumps(data).encode())

    def test_size_and_schema(self):
        with self.assertRaises(ValueError):load_pilot_artifact(b' '*20_000_001)
        with self.assertRaises(ValueError):load_pilot_artifact(b'{"schema":2}')


if __name__=='__main__':unittest.main()
