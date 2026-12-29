from dataclasses import replace

from battle_engine import Attack, Card
from tools.profile255 import profile


import unittest


class ProfileTests(unittest.TestCase):
    def test_empty_and_trainer(self):
        assert profile([]) == profile([Card('1', 'A', 'item')]) == [0.0] * 8


    def test_effects_and_scales(self):
        card = Card('1', 'A', 'pokemon', stage=2, hp=220, attacks=(
            Attack('a', ('water',) * 2, 30, 'snipe_20_bench'),
            Attack('b', ('water',) * 5, 200, 'lock_retreat'),
        ))
        ramp = Card('2', 'B', 'pokemon', attacks=(
            Attack('c', (), 0, 'zone_water_one_bench'),
        ))
        result = profile([card, ramp])
        assert result == [0.5, 0.5, 0.5, 0.5, 0.25, 0.5, 0.5, 0.5]
        assert all(type(value) is float for value in result)


    def test_permutation_identity_and_multiplicity(self):
        basic = Card('1', 'A', 'pokemon', hp=100)
        item = Card('2', 'B', 'item')
        renamed = replace(basic, id='99', name='Different ex')
        assert profile([basic, item]) == profile([item, renamed])
        assert profile([basic, item, basic])[0] == 2 / 3
