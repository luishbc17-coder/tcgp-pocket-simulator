import unittest
from action_adaptive import fit_adaptive
from deck_pilot import planner_from_adaptive,describe
from development_model import integrated_policy
from opening_model import FEATURES as OPENING_FEATURES
from regression_guard import FEATURES,KINDS,RegressionGuardPilot,guard_policy
from self_play import policy_id,entry,make_agent
from training_agent import Profile
from turn_combo import fast_draw_policy


def base():
    planner=planner_from_adaptive(entry('Adaptativa',Profile().export(),fit_adaptive([])))
    opening=dict(schema=1,features=list(OPENING_FEATURES),weights=[0.]*len(OPENING_FEATURES),
                 cutoff=.5,reference_id=policy_id(fast_draw_policy(planner)))
    return integrated_policy(planner,opening)


def model(ref,cutoff=None):
    return dict(schema=1,reference_id=policy_id(ref),features={k:list(v) for k,v in FEATURES.items()},
                heads={k:dict(weights=[0.]*(len(FEATURES[k])-1)+[1.],cutoff=cutoff) for k in KINDS})


class GuardTests(unittest.TestCase):
    def test_reference_and_identity(self):
        ref=base();candidate=guard_policy(ref,model(ref))
        self.assertNotEqual(policy_id(ref),policy_id(candidate))
        self.assertEqual(describe(candidate)['regression_guard_reference'],policy_id(ref))
        self.assertIsInstance(make_agent({},candidate),RegressionGuardPilot)
        broken=model(ref);broken['reference_id']='other'
        with self.assertRaises(ValueError):guard_policy(ref,broken)
        with self.assertRaises(ValueError):guard_policy(candidate,model(candidate))

    def test_one_intervention_even_if_allowed(self):
        ref=base()
        p=RegressionGuardPilot({},ref,model(ref,.5));a=[0.]*(len(FEATURES['opening'])-1);b=[0.]*(len(FEATURES['development'])-1)
        self.assertFalse(p._permit('opening',a,.8))
        self.assertTrue(p._permit('development',b,.8))
        self.assertEqual(p.pilot_counts['regression_guard_opening_veto'],1)
        p=RegressionGuardPilot({},ref,model(ref,.5))
        self.assertTrue(p._permit('opening',a,.1))
        self.assertTrue(p._permit('development',b,.8))

    def test_disabled_and_invalid(self):
        ref=base();p=RegressionGuardPilot({},ref,model(ref))
        self.assertTrue(p._permit('development',[0.]*(len(FEATURES['development'])-1),.9))
        m=model(ref);m['heads']['opening']['weights'][0]=float('nan')
        with self.assertRaises(ValueError):guard_policy(ref,m)
        m=model(ref);m['heads']['opening']['cutoff']=-.1
        with self.assertRaises(ValueError):guard_policy(ref,m)


if __name__=='__main__':unittest.main()
