from copy import deepcopy
from dataclasses import FrozenInstanceError
from random import Random
import unittest
from battle_engine import Card, Attack
from tools.immutable489 import share_metadata, schedule

class ImmutableTests(unittest.TestCase):
    def setUp(self):
        self.attack=Attack('test',('colorless',),10)
        self.card=Card('id','test','pokemon',attacks=(self.attack,))
    def test_isolated_graph_and_rng(self):
        state={'hand':[self.card,self.card],'energy':[1], 'rng':Random(37), 'attack':self.attack}
        with share_metadata(Card,Attack) as stats:
            clone=deepcopy(state)
            self.assertIs(clone['hand'][0],self.card)
            self.assertIs(clone['attack'],self.attack)
            self.assertEqual(stats['unique_objects'],2)
            self.assertIsNot(clone['hand'],state['hand'])
            clone['energy'].append(2)
            self.assertEqual(state['energy'],[1])
            self.assertEqual(clone['rng'].getstate(),state['rng'].getstate())
            clone['rng'].random()
            self.assertNotEqual(clone['rng'].getstate(),state['rng'].getstate())
            with self.assertRaises(FrozenInstanceError): self.card.hp=50
        self.assertIsNot(deepcopy(self.card),self.card)
    def test_reject_and_restore(self):
        bad=Card('id','test','pokemon',tags=['not immutable'])
        with self.assertRaises(ValueError):
            with share_metadata(Card,Attack): deepcopy(bad)
        self.assertFalse(hasattr(Card,'__deepcopy__'))
        class Derived(Card): pass
        with self.assertRaises(ValueError):
            with share_metadata(Card,Attack): deepcopy(Derived('id','test','pokemon'))
    def test_schedule(self):
        s=schedule()
        self.assertEqual(len({r[4] for r in s}),8)
        self.assertEqual(set((r[0],r[1]) for r in s),{(0,0),(0,1),(1,0),(1,1)})
