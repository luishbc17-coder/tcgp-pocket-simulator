from copy import deepcopy
from importlib.util import find_spec
from random import Random
from unittest import TestCase, skipUnless
from zipfile import BadZipFile

from battle_engine import Battle, Card, Player, InPlay, RuleError
from benchmark11 import tasks
import lab11


def mon(name):
    return InPlay(Card(name, name, 'pokemon', hp=90, points=1), damage=30)


class TestCycle11(TestCase):
    def board(self, effect):
        b = Battle.__new__(Battle)
        b.current = b.first = 0
        b.finished = False
        b._in_turn = True
        b.turn = 5
        b.rng = Random(1)
        b.log = []
        b.stadium = None
        card = Card(effect, effect, 'supporter', effect=effect)
        p = Player([], ('water',), active=mon('A'), hand=[card])
        foe = Player([], ('water',), active=mon('B'))
        b.players = [p, foe]
        side = p if effect == 'lyra' else foe
        side.bench = [mon('twin'), mon('twin')]
        return b, card, side

    def test_second_identical_target(self):
        for effect in ('sabrina', 'cyrus', 'lyra'):
            with self.subTest(effect=effect):
                b, card, side = self.board(effect)
                first, second = side.bench
                b.play_trainer(card, target=second)
                self.assertIs(side.active, second)
                self.assertIs(side.bench[0], first)
                self.assertEqual(len(set(map(id, side.all_in_play()))), 3)

    def test_reject_detached_copy(self):
        for effect in ('sabrina', 'cyrus', 'lyra'):
            b, card, side = self.board(effect)
            with self.assertRaises(RuleError):
                b.play_trainer(card, target=deepcopy(side.bench[1]))
            self.assertIn(card, b.players[0].hand)

    def test_new_panel(self):
        cases = tasks()
        self.assertEqual(len({s+r for _, _, s, r in cases}), 3280)
        self.assertTrue(all(j >= 5 and i != j for i, j, _, _ in cases))
        self.assertIn((4, 5, 5500405000, 2), cases)

    def test_invalid_inputs(self):
        with self.assertRaises(BadZipFile):
            lab11.read_snapshot(b'bad zip')
        with self.assertRaises(ValueError):
            lab11.run(b'', 7, 7, 8, 1)

    @skipUnless(find_spec('streamlit'), 'Streamlit required for UI smoke test')
    def test_empty_screen(self):
        from streamlit.testing.v1 import AppTest
        app = AppTest.from_string('import streamlit as st\nimport lab11\nlab11.render(st)').run()
        self.assertFalse(app.exception)
        self.assertEqual(len(app.info), 1)
