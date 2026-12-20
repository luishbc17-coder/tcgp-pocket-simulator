from unittest import TestCase
from dataclasses import replace

from battle_engine import Attack, Battle, Card, InPlay
from ko_preview import KnockoutPreview
from strategic_agent import StrategicAgentV097


def situation():
    move = Attack('Strike', ('water',), 40)
    basic = Card('a', 'A', 'pokemon', points=1, hp=120, element='water', attacks=(move,))
    deck = [replace(basic, name=str(i), id=str(i)) for i in range(20)]
    battle = Battle(deck, deck, ('water',), ('water',), force_first=0)
    battle.begin_turn()
    p, foe = battle.players
    p.active = InPlay(replace(basic, points=2), energy=['water'], damage=40)
    p.bench = [InPlay(replace(basic, name='Reserve'), energy=['water'])]
    incoming = Attack('Risk', ('water', 'water'), 80)
    foe.active = InPlay(replace(basic, attacks=(incoming,)), energy=['water'])
    return battle, p, foe


class PreviewTests(TestCase):
    def test_escape_one_attachment_away(self):
        b, p, foe = situation()
        self.assertIsNone(StrategicAgentV097()._retreat_option(b))
        state = b.rng.getstate()
        pilot = KnockoutPreview()
        self.assertIs(pilot._retreat_option(b), p.bench[0])
        foe.hand.clear()
        foe.deck.reverse()
        self.assertIs(pilot._retreat_option(b), p.bench[0])
        self.assertEqual(foe.active.energy, ['water'])
        self.assertEqual(b.rng.getstate(), state)
        self.assertFalse(p.retreated)

    def test_keep_ko(self):
        b, p, foe = situation()
        foe.active.damage = 80
        self.assertIsNone(KnockoutPreview()._retreat_option(b))

    def test_no_unsafe_or_illegal_switch(self):
        for change in ('lethal', 'locked', 'cost', 'unready', 'mixed', 'two_short'):
            with self.subTest(change=change):
                b, p, foe = situation()
                if change == 'lethal':
                    p.bench[0].damage = 40
                elif change == 'locked':
                    p.active.retreat_locked = True
                elif change == 'cost':
                    p.active.card = replace(p.active.card, retreat=2)
                elif change == 'unready':
                    p.bench[0].energy.clear()
                elif change == 'mixed':
                    foe.energy_types = ('water', 'grass')
                else:
                    foe.active.energy.clear()
                self.assertIsNone(KnockoutPreview()._retreat_option(b))

    def test_single_point_when_loss_is_imminent(self):
        b, p, foe = situation()
        p.active.card = replace(p.active.card, points=1)
        self.assertIsNone(KnockoutPreview()._retreat_option(b))
        foe.points = 2
        self.assertIs(KnockoutPreview()._retreat_option(b), p.bench[0])
