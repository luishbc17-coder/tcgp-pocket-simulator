import os
import unittest
from random import Random
from battle_engine import Attack,Battle,Card,InPlay
from planning_agent import PlanningAgentV098
from tools.native_energy514 import NativeBatch,PayableBatch
from tools.rust_energy509 import KINDS
from tools.native514 import TASKS
from tools.structural504 import schedule

class BatchTests(unittest.TestCase):
    def make(self,energy,jam=False):
        attacks=(Attack('fixture',('fire',),10),Attack('fixture2',('fire','colorless'),20))
        card=Card('fixture','fixture','pokemon',hp=50,attacks=attacks)
        return InPlay(card,energy=list(energy),stompy_jammed=jam),attacks

    def test_parity_cache_mutation(self):
        b=PayableBatch(capacity=16)
        mon,attacks=self.make(['fire'])
        for energy in (['fire'],['water'],['fire','fire'],[],['fire','water']):
            for jam in (False,True):
                mon.energy=list(energy);mon.stompy_jammed=jam
                for attack in attacks:
                    self.assertEqual(b.payable(mon,attack),Battle.can_pay_energy(mon,attack))
                    self.assertEqual(b.payable(mon,attack),Battle.can_pay_energy(mon,attack))
        self.assertGreater(b.stats['cache_hits'],0)
        self.assertLessEqual(b.stats['max_cache_entries'],16)

    def test_scope_and_unknown_fallback(self):
        b=PayableBatch()
        base=PlanningAgentV098
        wrapper=b.agent_class(base)
        mon,attacks=self.make(['unknown'])
        self.assertEqual(wrapper._payable(mon,attacks[0]),base._payable(mon,attacks[0]))
        self.assertEqual(b.stats['fallback_calls'],1)
        self.assertIsNot(wrapper._payable,base._payable)
        class Custom(base):
            @staticmethod
            def _payable(mon,attack):return False
        self.assertIs(b.agent_class(Custom),Custom)

    def test_disjoint_schedule(self):
        prior=sum([schedule(start,seed) for start,seed in ((795000000,489731),(796000000,494731),(797000000,499731),(798000000,504732),(799000000,509731))],[])
        def pairs(rows):return {(r[0],r[1],*sorted(r[2:4])) for r in rows}
        self.assertFalse(pairs(TASKS)&pairs(prior))
        self.assertEqual(len({r[4] for r in TASKS}),8)

    @unittest.skipUnless(os.environ.get('NATIVE514_LIB'),'isolated Rust library not built')
    def test_native_differential(self):
        rng=Random(514)
        native=NativeBatch(os.environ['NATIVE514_LIB'])
        b=PayableBatch(native,capacity=64)
        for _ in range(5000):
            energy=rng.choices(KINDS,k=rng.randrange(12))
            mon,attacks=self.make(energy,bool(rng.randrange(2)))
            attack=Attack('fixture3',tuple(rng.choices(KINDS,k=rng.randrange(6))),10)
            for a in (*attacks,attack):
                self.assertEqual(b.payable(mon,a),Battle.can_pay_energy(mon,a))
        self.assertGreater(b.stats['native_calls'],0)
        self.assertEqual(b.stats['native_calls'],b.stats['batch_calls'])
