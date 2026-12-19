import unittest
from unittest.mock import patch
from types import SimpleNamespace
from action_adaptive import fit_adaptive
from deck_pilot import planner_from_adaptive,describe
from development_model import integrated_policy,IntegratedPilot
from opening_model import FEATURES as OPENING_FEATURES
from strategic_recovery import FEATURES,Proposal,StrategicRecoveryPilot,recovery_policy,choose
from strategic_recovery_experiment import fit
from self_play import policy_id,entry,make_agent
from training_agent import Profile
from turn_combo import fast_draw_policy
from pilot_artifacts import load_pilot_artifact
import json


def fixture():
    planner=planner_from_adaptive(entry('Adaptativa',Profile().export(),fit_adaptive([])))
    opening=dict(schema=1,features=list(OPENING_FEATURES),weights=[0.]*len(OPENING_FEATURES),cutoff=.5,reference_id=policy_id(fast_draw_policy(planner)))
    return planner,opening,integrated_policy(planner,opening)


def model(ref,cutoff=None):
    return dict(schema=1,reference_id=policy_id(ref),features=list(FEATURES),weights=[1.]+[0.]*(len(FEATURES)-1),cutoff=cutoff)


def row(score):return Proposal('protection',('retreat','',1),tuple([score]+[0.]*(len(FEATURES)-1)))


class RecoveryTests(unittest.TestCase):
    def test_reference_and_artifact(self):
        planner,opening,ref=fixture();m=model(ref,.4);policy=recovery_policy(ref,m)
        self.assertIsInstance(make_agent({},policy),StrategicRecoveryPilot)
        self.assertEqual(describe(policy)['strategic_recovery_reference'],policy_id(ref))
        self.assertNotEqual(policy_id(ref),policy_id(policy))
        with self.assertRaises(ValueError):recovery_policy(policy,m)
        bad=dict(m,reference_id='different')
        with self.assertRaises(ValueError):recovery_policy(ref,bad)
        with self.assertRaises(ValueError):recovery_policy(ref,dict(m,weights=[float('nan')]*len(FEATURES)))
        artifact=dict(schema=1,planner_reference=planner,opening=opening,strategic_recovery=model(ref))
        self.assertFalse(load_pilot_artifact(json.dumps(artifact).encode())['experimental'])
        artifact['strategic_recovery']=m
        self.assertEqual(len(load_pilot_artifact(json.dumps(artifact).encode())['experimental']),1)

    def test_choose_and_one_intervention(self):
        _,_,ref=fixture();m=model(ref,.5)
        self.assertIsNone(choose([row(.4)],m));self.assertEqual(choose([row(.7),row(.8)],m),row(.8))
        p=StrategicRecoveryPilot({},ref,m);b=SimpleNamespace(finished=False)
        with patch('strategic_recovery.proposals',return_value=[row(.8)]) as opts,patch('strategic_recovery._apply') as apply,patch.object(IntegratedPilot,'_after_setup') as suffix:
            p._after_setup(b);p._after_setup(b)
            self.assertEqual(opts.call_count,1);self.assertEqual(apply.call_count,1);self.assertEqual(suffix.call_count,2)
        p=StrategicRecoveryPilot({},ref,model(ref))
        with patch('strategic_recovery.proposals') as opts,patch.object(IntegratedPilot,'_after_setup'):
            p._after_setup(b);opts.assert_not_called()

    def test_calibration_does_not_fit_weights(self):
        x=[1.]+[0.]*(len(FEATURES)-1)
        rows=[dict(verified=True,alternatives=[dict(features=x,delta=1,value_delta=.2)]) for _ in range(110)]
        c=[dict(verified=True,alternatives=[dict(features=x,delta=-1,value_delta=-.2)]) for _ in range(100)]
        a=fit(rows,rows,'id');b=fit(rows,c,'id')
        self.assertEqual(a['weights'],b['weights']);self.assertIsNone(b['cutoff']);self.assertGreater(a['cutoff'],0)

if __name__=='__main__':unittest.main()
