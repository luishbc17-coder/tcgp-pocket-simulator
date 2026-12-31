import unittest
from copy import deepcopy
from random import Random
from battle_engine import Attack,Battle,Card,InPlay,Player
from planning_agent import PlanningAgentV098
from structural_copy import StructuralCopier

class ExplicitCopyTests(unittest.TestCase):
    def setUp(self):
        self.attack=Attack('fixture',('fire',),10)
        self.card=Card('id','fixture','pokemon',hp=50,attacks=(self.attack,))
    def test_frozen_metadata_and_mutable_graph(self):
        copier=StructuralCopier(([self.card],[self.card]))
        mon=InPlay(self.card,energy=['fire'])
        graph={'a':[mon,mon], 'card':self.card,'attack':self.attack}
        clone=copier(graph)
        self.assertEqual(clone,deepcopy(graph))
        self.assertIs(clone['a'][0],clone['a'][1])
        self.assertIsNot(clone['a'][0],mon)
        self.assertIs(clone['card'],self.card)
        self.assertIs(clone['attack'],self.attack)
        clone['a'][0].energy.append('water')
        self.assertEqual(mon.energy,['fire'])
        self.assertIsNot(deepcopy(self.card),self.card)
    def test_invalid_metadata_and_new_card_fallback(self):
        bad=Card('x','mutable','pokemon',tags=['bad'])
        copier=StructuralCopier(([bad],[self.card]))
        clone=copier([bad])
        self.assertIsNot(clone[0],bad)
        clone[0].tags.append('new')
        self.assertEqual(bad.tags,['bad'])
        new=Card('y','new','pokemon')
        self.assertIsNot(copier([new])[0],new)
    def test_rng_and_battle_agent_alias(self):
        b=object.__new__(Battle)
        b.rng=Random(17);b.rng.gauss(0,1)
        b.players=[Player([self.card],('fire',))]
        initial=b.rng.getstate()
        copier=StructuralCopier(([self.card],[self.card]))
        bc,agents=copier((b,[{'battle':b,'rng':b.rng}]))
        self.assertIs(agents[0]['battle'],bc)
        self.assertIs(agents[0]['rng'],bc.rng)
        expected=deepcopy(b.rng)
        self.assertEqual(bc.rng.getstate(),initial)
        self.assertEqual([bc.rng.gauss(0,1) for _ in range(200)],[expected.gauss(0,1) for _ in range(200)])
        self.assertEqual(b.rng.getstate(),initial)
    def test_agent_local_and_fallback(self):
        copier=StructuralCopier(([self.card],[self.card]))
        base=PlanningAgentV098
        projected=copier.agent_class(base)
        m=InPlay(self.card,energy=['fire'])
        self.assertEqual(vars(projected._clone(m)),vars(base._clone(m)))
        self.assertIs(projected._clone(m).pre_evolutions,m.pre_evolutions)
        self.assertIsNot(projected._clone(m).energy,m.energy)
        self.assertIs(base._clone,PlanningAgentV098._clone)
        class Derived(InPlay):pass
        self.assertIs(type(projected._clone(Derived(self.card))),Derived)
        class Custom(base):
            @staticmethod
            def _clone(mon):return mon
        self.assertIs(copier.agent_class(Custom),Custom)
    def test_cyclic_graph(self):
        a=[];a.append(a);a.append(self.card)
        c=StructuralCopier(([self.card],[self.card]))(a)
        self.assertIs(c[0],c);self.assertIs(c[1],self.card)

    def test_benchmark_schedule_and_gate(self):
        from tools.structural504 import schedule,validate_pair
        tasks=schedule()
        prior=sum([schedule(start,seed) for start,seed in ((795000000,489731),(796000000,494731),(797000000,499731))],[])
        def pairs(rows):return {(r[0],r[1],*sorted(r[2:4])) for r in rows}
        self.assertFalse(pairs(tasks)&pairs(prior))
        self.assertEqual(len({r[4] for r in tasks}),8)
        task=tasks[0];r=dict(mode='reference',seed=task[4],schedule=list(task),trace=dict(seed=task[4],simulations=2,decisions=[dict(simulations=1)]),branches=1,branch_digest='same',wall_seconds=1.,cpu_seconds=1.,peak_rss_kib=100)
        s=dict(r,mode='candidate',counters=dict(graph_copies=1,rng_copies=1,projection_copies=1,immutable_objects=1))
        validate_pair(r,s,task)
        with self.assertRaises(ValueError):validate_pair(r,dict(s,branch_digest='different'),task)
        with self.assertRaises(ValueError):validate_pair(r,dict(s,peak_rss_kib=float('nan')),task)
