import unittest
from random import Random

import champion_runtime as champion
import champion_energy as earlier
import champion_energy_targeted as targeted
from champion_decisions import audit_match
from strategic_agent import StrategicAgentV097
from test_champion_decisions import deck


def vec(**kwargs):
    return [kwargs.get(k,0.) for k in earlier.FEATURES]


def model():
    w=vec(target_stage=.2)
    return dict(schema=1,policy_id=champion.ID,features=list(earlier.FEATURES),
                cutoff=earlier.CUTOFF,ridge=earlier.RIDGE,weights=w)


CONTEXT=dict(turn=2,own_points=0,rival_points=1,own_active=dict(hp_fraction=.25))


class TargetedTests(unittest.TestCase):
    def test_exploration_is_guarded_and_seed_deterministic(self):
        options=[vec(),vec(target_stage=1),vec(target_stage=2,danger=1)]
        a=targeted.exploration('energy',0,options,Random(7),model())
        self.assertEqual(a,targeted.exploration('energy',0,options,Random(7),model()))
        self.assertEqual(a[0],1)
        self.assertGreater(a[1],1)
        self.assertIsNone(targeted.exploration('energy',0,[vec(ko=1),vec()],Random(0),model()))

    def test_context_features_depend_on_public_state(self):
        a=targeted.design(vec(),vec(active=1),CONTEXT)
        b=targeted.design(vec(),vec(active=1),
                          dict(turn=12,own_points=2,rival_points=1,own_active=dict(hp_fraction=1)))
        self.assertEqual(list(a[:len(earlier.FEATURES)]),list(b[:len(earlier.FEATURES)]))
        self.assertNotEqual(list(a[len(earlier.FEATURES):]),list(b[len(earlier.FEATURES):]))
        self.assertEqual(len(a),len(targeted.FEATURES))

    def test_fit_and_guard(self):
        rows=[dict(seed=i,offset=0,policy_id=champion.ID,reference='right',
                   branches=[dict(kind='energy',verified=True,prior=vec(),
                                  alternative=vec(target_stage=1),context=CONTEXT,
                                  outcome='left',delta=1)]) for i in range(100)]
        m=targeted.fit(rows,set(range(100)),model())
        self.assertEqual(m['samples'],100)
        self.assertEqual(len(targeted.digest(m)),64)
        self.assertEqual(targeted.select(vec(),[vec(target_stage=1),vec(target_stage=2,danger=1)],CONTEXT,m),0)
        with self.assertRaises(ValueError):
            targeted.fit(rows,set(range(1,101)),model())

    def test_new_holdout_disjoint(self):
        self.assertFalse(targeted.deck_ids(targeted.HOLDOUT)&
                         (targeted.deck_ids(targeted.TRAIN)|targeted.deck_ids(earlier.TRAIN)|
                          targeted.deck_ids(earlier.HOLDOUT)))
        self.assertFalse(targeted.keyset(earlier.tasks(targeted.HOLDOUT,128))&
                         targeted.keyset(earlier.tasks(targeted.TRAIN,64)))

    def test_real_targeted_replay(self):
        def selector(kind,index,features,rng):
            return next(i for i in range(len(features)) if i!=index),2.0
        r=audit_match(deck('L'),deck('R'),('water',),('water',),{},745123,0,
                      factory=StrategicAgentV097,policy_id='test',families=('energy',),selector=selector)
        self.assertEqual(len(r['branches']),1)
        self.assertTrue(r['branches'][0]['verified'])
        self.assertEqual(r['branches'][0]['sampling_weight'],2.)
        # Proposals cannot select the original action as a fake intervention.
        with self.assertRaises(ValueError):
            audit_match(deck('L'),deck('R'),('water',),('water',),{},745123,0,
                        factory=StrategicAgentV097,policy_id='test',families=('energy',),
                        selector=lambda kind,index,features,rng:(index,2.))
