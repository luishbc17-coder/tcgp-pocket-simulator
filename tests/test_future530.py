import os
import unittest
from random import Random
from types import SimpleNamespace
from battle_engine import Card,Attack,InPlay,Player
from planning_agent import PlanningAgentV0914
from neural195 import Neural195Direct
from tools.future530 import FutureBlock,NativeFuture,solve_python,KINDS

class FutureTests(unittest.TestCase):
    def generate(self,seed):
        rng=Random(seed)
        def card(i):
            attacks=tuple(Attack(f'a{j}',tuple(rng.choices(KINDS,k=rng.randrange(4))),rng.randrange(0,151,10),
                rng.choice(['','','','draw_1','recoil_10','tail_strike'])) for j in range(rng.randrange(1,4)))
            return Card(str(i),f'mon {i}'+(' ex' if i%2 else ''),'pokemon',hp=100,points=1+i%2,element=rng.choice(KINDS[:8]),
                          weakness=rng.choice(KINDS[:8]),retreat=1,attacks=attacks,ability=rng.choice(['','fur_coat','safeguard_ex','disguise']))
        def mon(i):
            return InPlay(card(i),damage=rng.randrange(0,91,10),energy=rng.choices(KINDS[:8],k=rng.randrange(5)),
                stompy_jammed=rng.choice([False,True]),stiffened=rng.choice([False,True]),scorching_guard=rng.choice([False,True]),
                teary_reduction=rng.choice([False,True]),disguise_spent=rng.choice([False,True]))
        own=[mon(i) for i in range(rng.randrange(1,5))]
        enemy=mon(9)
        p=Player([],('water',),active=own[0],bench=own[1:],turns_taken=2)
        # Include legal next-turn evolution choices for the first monster.
        p.hand=[Card('evo','evolved','pokemon',stage=1,evolves_from=own[0].card.name,hp=120,points=1,element='water',
                      attacks=(Attack('evolution attack',('water',),80),))]
        return own,enemy,p,rng.choice(KINDS[:8]),bool(seed%2)
    def assert_parity(self,backend):
        a=PlanningAgentV0914();block=FutureBlock(backend);b=block.agent_class(PlanningAgentV0914)()
        for i in range(500):
            own,enemy,p,zone,ko=self.generate(i)
            if i%3==0:
                stadium=Card('stadium','fixture','stadium',effect='bounded_field')
                a._context_battle=b._context_battle=SimpleNamespace(stadium=stadium)
            else:a._context_battle=b._context_battle=None
            args=(own,0,enemy,p,zone,0,ko)
            self.assertEqual(a._future_best(*args),b._future_best(*args),i)
        self.assertGreater(block.stats['plain_candidates'],0)
        self.assertGreater(block.stats['special_candidates'],0)
        self.assertGreater(block.stats['block_calls'],0)
        self.assertLessEqual(block.stats['max_cache_entries'],4096)
    def test_python_block(self):
        self.assert_parity(None)
    def test_stable_cache_and_mro(self):
        b=FutureBlock(capacity=2)
        # equal score; first in original group/attachment/attack order wins
        owned=(0,0,0,0,0,0,0,0,0);req=owned
        r=(*owned,*req,0,50,50,1,0,0,0,0,0)
        self.assertEqual(b.winner(2,[r,r]),(0,0,1950,1))
        self.assertEqual(b.winner(2,[r,r]),(0,0,1950,1))
        self.assertEqual(b.stats['cache_hits'],1)
        self.assertIs(b.agent_class(Neural195Direct)._sequence_options,Neural195Direct._sequence_options)
    @unittest.skipUnless(os.getenv('FUTURE530_LIB'),'native library unavailable')
    def test_native_block(self):
        self.assert_parity(NativeFuture(os.environ['FUTURE530_LIB']))
    @unittest.skipUnless(os.getenv('FUTURE530_LIB'),'native library unavailable')
    def test_native_randomized(self):
        native=NativeFuture(os.environ['FUTURE530_LIB']);rng=Random(530)
        for i in range(3000):
            rows=[]
            for j in range(rng.randrange(1,25)):
                own=tuple(rng.randrange(5) for _ in range(9));req=tuple(rng.randrange(3) for _ in range(8))+(0,)
                rows.append((*own,*req,rng.randrange(8),rng.randrange(151),rng.randrange(1,201),rng.randrange(1,4),
                             rng.randrange(16),rng.randrange(51),rng.randrange(500),j//3,j%3))
            zone=rng.randrange(9)
            self.assertEqual(native(zone,rows),solve_python(zone,rows),i)
