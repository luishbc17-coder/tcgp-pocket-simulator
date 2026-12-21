import unittest
import math
from copy import deepcopy

import champion_energy as earlier
import champion_energy_targeted as targeted
import champion_energy_confidence as gate
import champion_runtime as champion


def vec(**kwargs):
    return [kwargs.get(k,0.) for k in earlier.FEATURES]


def event(stage=1.):
    return dict(prior=vec(),alternative=vec(target_stage=stage),
                context=dict(turn=4,own_points=0,rival_points=1,own_bench=2,
                             own_active=dict(hp_fraction=.4,energy=1),
                             rival_active=dict(hp_fraction=.8,energy=2)))


def fixed():
    n=len(gate.FEATURES)
    return dict(schema=1,policy_id=champion.ID,features=list(gate.FEATURES),ridge=gate.RIDGE,
                mean=[0.]*n,scale=[1.]*n,benefit=[math.log(.1/.9)]+[0.]*n,
                harm=[math.log(.03/.97)]+[0.]*n)


class ConfidenceTests(unittest.TestCase):
    def test_fit_separate_harm_and_benefit(self):
        rows=[]
        for i in range(150):
            e=event(1. if i<50 else -1. if i<100 else 0.)
            ref='left' if 50<=i<100 else 'right'
            delta=1 if i<50 else -1 if i<100 else 0
            e.update(kind='energy',verified=True,delta=delta,
                     outcome='left' if delta==1 else 'right')
            rows.append(dict(seed=i,offset=0,policy_id=champion.ID,reference=ref,branches=[e]))
        m=gate.fit(rows,set(range(150)))
        good,bad=gate.predict(event(1.),m),gate.predict(event(-1.),m)
        self.assertGreater(good[0],bad[0])
        self.assertLess(good[1],bad[1])
        self.assertEqual(m['samples'],150)
        with self.assertRaises(ValueError):
            gate.fit(rows,set(range(1,151)))

    def test_gate_abstains(self):
        self.assertFalse(gate.accepts((.10,.07),(0.,.06)))
        self.assertFalse(gate.accepts((.03,.05),(0.,.06)))
        self.assertTrue(gate.accepts((.10,.03),(.03,.06)))
        self.assertFalse(gate.accepts((.9,.01),None))
        model=fixed()
        self.assertAlmostEqual(gate.predict(event(),model)[0],.1)
        model['scale'][0]=0
        with self.assertRaises(ValueError):
            gate.validate(model)

    def test_calibration_uses_entire_panel_and_can_disable(self):
        rows=[dict(seed=i,offset=0,reference='right',
                   candidate='left' if i<10 else 'right',events=[event()] if i<50 else [])
              for i in range(100)]
        rule,s=gate.calibrate(rows,fixed(),set(range(100)))
        self.assertIsNotNone(rule)
        self.assertTrue(all(r['games']==100 for r in s))
        self.assertEqual(next(r for r in s if r['rule']==rule)['accepted'],50)
        broken=deepcopy(rows)
        broken[-1]['candidate']='left'
        with self.assertRaises(ValueError):
            gate.calibrate(broken,fixed(),set(range(100)))
        for r in rows:
            r['candidate']=r['reference']
        self.assertIsNone(gate.calibrate(rows,fixed(),set(range(100)))[0])

    def test_final_holdout_disjoint(self):
        used=set.union(*(targeted.deck_ids(p) for p in
                         (earlier.TRAIN,earlier.HOLDOUT,targeted.TRAIN,targeted.HOLDOUT)))
        self.assertFalse(used&targeted.deck_ids(gate.HOLDOUT))
        self.assertFalse(targeted.keyset(earlier.tasks(gate.HOLDOUT,128))&
                         targeted.keyset(earlier.tasks(targeted.HOLDOUT,128)))
