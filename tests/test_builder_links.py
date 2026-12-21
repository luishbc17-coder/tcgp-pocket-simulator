import unittest
from battle_engine import Card, Attack
from builder_links import explain, weights_for


class LinkTests(unittest.TestCase):
    def setUp(self):
        self.attacker = Card('a','A','pokemon',element='lightning',
                             attacks=(Attack('Hit',('colorless',)*3,20,'lightning_each_plus_20'),))
        self.pool = {'a':self.attacker, 'b':Card('b','B','item',effect='electric_generator')}

    def test_no_unavailable_trainer(self):
        get = lambda k: (self.pool[k], '')
        self.assertFalse(explain({'a':2}, ['a'], [], ['lightning'], get))
        self.assertIn('se sair cara', explain({'a':2,'b':1}, ['a'], [], ['lightning'], get))
        self.assertFalse(explain({'a':2,'b':1}, ['a'], [], ['fire'], get))

    def test_variant_keeps_original_weights(self):
        weights = {'research':13}
        variant = weights_for([self.attacker], ['lightning'], weights)
        self.assertIn('electric_generator', variant)
        self.assertEqual(weights, {'research':13})
        self.assertEqual(weights_for([self.attacker], ['fire'], weights), weights)

    def test_require_matching_target(self):
        source = Card('s','Source','pokemon',ability='ice_maker')
        pool = {'s':source, 'a':self.attacker}
        get = lambda k: (pool[k], '')
        self.assertFalse(explain(pool, ['a'], ['s'], ['water'], get))
        pool['a'] = Card('a','A','pokemon',element='water',attacks=(Attack('Hit',('water',)*2,90),))
        self.assertIn('Source', explain(pool, ['a'], ['s'], ['water'], get))
        self.assertFalse(explain(pool, ['a'], ['s'], ['fire'], get))
