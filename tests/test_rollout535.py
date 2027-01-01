import os
import unittest
import ctypes
from random import Random
from tools.rollout535 import fixture,reference,pack,preflight,NativeRollout,UnsupportedCheckpoint,digest,tape_for,rng_after,MAX_WORDS

class TestRollout535(unittest.TestCase):
    def test_bulk_rng_matches_wordwise(self):
        for seed in range(32):
            b=fixture(835000000+seed,seed%5)
            state=b.rng.getstate()
            for offset in (0,1,623,624,625,1250):
                r=Random();r.setstate(state);r.getrandbits(offset*32)
                b.rng.setstate(r.getstate())
                start=r.getstate()
                expected=[ctypes.c_int32(r.getrandbits(32)).value for _ in range(MAX_WORDS)]
                self.assertEqual(tape_for(b),expected)
                self.assertEqual(b.rng.getstate(),start)
                for count in (0,1,17,511,512):
                    rr=Random();rr.setstate(start)
                    for _ in range(count):rr.getrandbits(32)
                    self.assertEqual(rng_after(start,count),rr.getstate())
    def test_reference_checkpoints(self):
        turns=coins=draws=0
        events={e:0 for e in (" evolves "," plays Fixture 0-research"," plays Fixture 1-potion"," heals "," draws ","-pokeball","-serenas_choice","-copycat","-x_speed","-red_card","-super_potion","-sabrina","-cyrus","-repel","-max_repel","-leaf","Rabbit Jumping:","Psychic Blaster:","Slam:","Double Headbutt:","Triple Slap:","-abandoned_station:", "-arcade:", "Hiking Trail:", "Soothing Shore:")}
        for i in range(200):
            b=fixture(844100000+i,i%5);d=pack(b)
            turn=b.turn;start=len(b.log);trace,state=reference(b)
            for e in events:events[e]+=sum(e in line for line in b.log[start:])
            self.assertEqual(trace[0][0],turn)
            self.assertEqual(d[0],570)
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
            seed=844000000+i;prefix=i%5
            b=fixture(seed,prefix);before=pack(b);n=native(b)
            self.assertEqual(pack(b),before,'native modified checkpoint')
            ref=reference(fixture(seed,prefix))
            self.assertEqual(n,ref,f'seed={seed} prefix={prefix}')
            self.assertEqual(n,ref,i)

