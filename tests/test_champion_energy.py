import unittest
from copy import deepcopy

import champion_runtime as champion
from champion_energy import (CUTOFF, FEATURES, HOLDOUT, RIDGE, TRAIN,
                             fit, guard, select, stats, tasks, validate)


def vec(**values):
    return [values.get(k,0.) for k in FEATURES]


def row(seed, better=True):
    return dict(seed=seed,offset=0,policy_id=champion.ID,
                reference='right' if better else 'left',
                branches=[dict(kind='energy',verified=True,
                               prior=vec(),alternative=vec(target_stage=1),
                               outcome='left' if better else 'right',
                               delta=1 if better else -1)])


class ChampionEnergyTests(unittest.TestCase):
    def test_separate_decks_and_seeds(self):
        self.assertFalse((set(TRAIN[0])|set(TRAIN[1])) &
                         (set(HOLDOUT[0])|set(HOLDOUT[1])))
        first={s+o for _,_,s,o in tasks(TRAIN,64)}
        second={s+o for _,_,s,o in tasks(HOLDOUT,128)}
        self.assertFalse(first & second)
        self.assertEqual(len(first),1536)
        self.assertEqual(len(second),2304)

    def test_guard_preserves_immediate_opportunities(self):
        for name in ('finish','ko','ready'):
            self.assertFalse(guard(vec(**{name:1}),vec()))
        self.assertFalse(guard(vec(),vec(danger=1)))
        self.assertTrue(guard(vec(),vec(target_stage=1)))

    def test_fit_uses_verified_labels_including_unchanged(self):
        rows=[row(i) for i in range(100)]
        for r in rows[:30]:
            r['branches'][0].update(outcome='right',delta=0)
        model=fit(rows,set(range(100)))
        self.assertEqual(model['samples'],100)
        self.assertEqual(model['labels'][0],30)
        self.assertEqual(model['cutoff'],CUTOFF)
        self.assertEqual(model['ridge'],RIDGE)
        self.assertEqual(select(vec(),[vec(),vec(target_stage=1)],model),1)
        self.assertIsNone(select(vec(ko=1),[vec(target_stage=1)],model))
        broken=deepcopy(rows)
        broken[0]['branches'][0]['verified']=False
        with self.assertRaises(ValueError):
            fit(broken,set(range(100)))
        with self.assertRaises(ValueError):
            fit(rows,set(range(1,101)))

    def test_reject_invalid_weights(self):
        model=fit([row(i) for i in range(100)],set(range(100)))
        model['weights'][0]=float('nan')
        with self.assertRaises(ValueError):
            validate(model)

    def test_draw_is_nonwin(self):
        summary=stats([dict(reference='draw',candidate='left',events=[1]),
                       dict(reference='left',candidate='draw',events=[1]),
                       dict(reference='right',candidate='right',events=[])])
        self.assertEqual(summary['improved'],1)
        self.assertEqual(summary['worsened'],1)
        self.assertEqual(summary['delta'],0)
        self.assertEqual(summary['interventions'],2)
