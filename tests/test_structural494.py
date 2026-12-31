import unittest
from copy import copy,deepcopy,_deepcopy_dispatch
from random import Random
from battle_engine import Card,InPlay
from planning_agent import PlanningAgentV098
from tools.immutable489 import validate,schedule
from tools.structural494 import copy_rng,clone_projection,candidate,TASKS

class StructuralTests(unittest.TestCase):
    def test_rng_state_and_alias(self):
        for cached in (False,True):
            r=Random(182)
            if cached:r.gauss(0,1)
            initial=r.getstate()
            ref=deepcopy(r)
            clone=copy_rng(r,{})
            self.assertEqual(clone.getstate(),ref.getstate())
            self.assertEqual([clone.gauss(0,1) for _ in range(100)], [ref.gauss(0,1) for _ in range(100)])
            self.assertEqual([clone.random() for _ in range(1000)],[ref.random() for _ in range(1000)])
            self.assertEqual(r.getstate(),initial)
            with candidate():
                graph=deepcopy([r,r]);self.assertIs(graph[0],graph[1]);self.assertIsNot(graph[0],r)
                self.assertEqual(graph[0].getstate(),r.getstate())
    def test_projection_matches_existing_copy(self):
        mon=InPlay(Card('id','fixture','pokemon',hp=50),energy=['fire'],damage=10)
        original=PlanningAgentV098._clone
        expected=original(mon)
        actual=clone_projection(mon,original,InPlay)
        self.assertEqual(vars(expected),vars(actual))
        self.assertIs(actual.card,mon.card)
        self.assertIs(actual.pre_evolutions,mon.pre_evolutions) # preserve original shallow semantics
        self.assertIsNot(actual.energy,mon.energy)
        actual.energy.append('water');self.assertEqual(mon.energy,['fire'])
        class Derived(InPlay): pass
        self.assertIs(type(clone_projection(Derived(mon.card),original,InPlay)),Derived)
    def test_restore_and_scope(self):
        original=PlanningAgentV098._clone
        with self.assertRaises(RuntimeError):
            with candidate():
                raise RuntimeError('test')
        self.assertIs(PlanningAgentV098._clone,original)
        self.assertNotIn(Random,_deepcopy_dispatch)
    def test_new_schedule(self):
        self.assertEqual(len({r[4] for r in TASKS}),8)
        self.assertEqual(set((r[0],r[1]) for r in TASKS),{(0,0),(0,1),(1,0),(1,1)})
        self.assertEqual({r[4] for r in TASKS},set(range(797_000_000,797_000_008)))
        prior=schedule()+schedule(796_000_000,494731)
        def pairs(rows): return {(r[0],r[1],*sorted(r[2:4])) for r in rows}
        self.assertFalse(pairs(prior)&pairs(TASKS))
        self.assertFalse({r[4] for r in prior}&{r[4] for r in TASKS})

    def test_divergent_rollout_rejected(self):
        r=dict(trace=dict(simulations=2,decisions=[dict(simulations=1)]),branch_digest='same',branches=1,wall_seconds=1.,cpu_seconds=1.,metadata={'rng_copies':1})
        validate(dict(reference=r,shared=dict(r)))
        with self.assertRaises(ValueError): validate(dict(reference=r,shared=dict(r,branch_digest='wrong')))
        with self.assertRaises(ValueError): validate(dict(reference=r,shared=dict(r,cpu_seconds=float('nan'))))
