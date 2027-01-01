import os
import unittest
from tools.rollout535 import fixture,reference,pack,preflight,NativeRollout,UnsupportedCheckpoint,digest

class TestRollout535(unittest.TestCase):
    def test_reference_checkpoints(self):
        turns=coins=draws=0
        events={e:0 for e in (" evolves "," plays Fixture 0-research"," plays Fixture 1-potion"," heals "," draws ","-pokeball","-serenas_choice","-copycat")}
        for i in range(200):
            b=fixture(835000000+i,i%5);d=pack(b)
            turn=b.turn;start=len(b.log);trace,state=reference(b)
            for e in events:events[e]+=sum(e in line for line in b.log[start:])
            self.assertEqual(trace[0][0],turn)
            self.assertEqual(d[0],545)
            self.assertEqual(trace[-1][4],1)
            self.assertLessEqual(trace[-1][0],30)
            coins+=trace[-1][5];draws+=trace[-1][3]==-1
            turns+=len(trace)-1
        self.assertGreater(turns,200)
        self.assertGreater(coins,0)
        self.assertGreater(draws,0)
        for e,n in events.items():self.assertGreater(n,0,e)
    def test_reject_unsupported_effect_state(self):
        b=fixture(835000001)
        b.players[0].active.poisoned=True
        with self.assertRaises(UnsupportedCheckpoint):pack(b)
        b.players[0].active.poisoned=False
        self.assertTrue(pack(b))
    @unittest.skipUnless(os.getenv('ROLLOUT535_LIB'),'native library unavailable')
    def test_native_complete_trajectories(self):
        native=NativeRollout(os.environ['ROLLOUT535_LIB'])
        for i in range(512):
            seed=836000000+i;prefix=i%5
            b=fixture(seed,prefix);before=pack(b);n=native(b)
            self.assertEqual(pack(b),before,'native modified checkpoint')
            ref=reference(fixture(seed,prefix))
            self.assertEqual(n,ref,f'seed={seed} prefix={prefix}')
            self.assertEqual(n,ref,i)

