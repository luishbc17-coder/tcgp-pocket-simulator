from dataclasses import replace
from unittest import TestCase

from battle_engine import Attack, Battle, Card, InPlay
from offensive_plan import CounterattackPlan
from strategic_agent import StrategicAgentV097


def position():
    basic = Card('a', 'A', 'pokemon', points=1, hp=120, element='water',
                 attacks=(Attack('Strike', ('water',), 50),))
    deck = [replace(basic, id=str(i), name=str(i)) for i in range(20)]
    b = Battle(deck, deck, force_first=1)
    b.begin_turn()
    b.end_turn()
    b.begin_turn()
    p, foe = b.players
    p.active = InPlay(basic, damage=40)
    p.bench = [InPlay(replace(basic, name='Reserve',
                              attacks=(Attack('Finish', ('water', 'water'), 120),)))]
    foe.active = InPlay(replace(basic, attacks=(Attack('Threat', ('water', 'water'), 80),)),
                        energy=['water'])
    foe.bench = []
    return b, p, foe


def choose(b, cls=CounterattackPlan):
    pilot = cls()
    pilot._context_battle = b
    return pilot.select_energy_target(b.players[b.current])


class CounterattackTests(TestCase):
    def test_follow_through(self):
        b, p, foe = position()
        reserve = p.bench[0]
        self.assertIs(choose(b, StrategicAgentV097), p.active)
        self.assertIs(choose(b), reserve)
        b.attach(choose(b))
        b.end_turn()
        b.begin_turn()
        b.attach(foe.active)
        b.attack(foe.active.available_attacks[0])
        self.assertIs(p.active, reserve)
        b.begin_turn()
        b.attach(choose(b))
        b.attack(reserve.available_attacks[0])
        self.assertEqual(b.winner, 0)

    def test_fallback(self):
        for case in ('finish_now', 'cannot_survive_loss', 'no_reply', 'wrong_promotion',
                     'no_obvious_energy', 'already_prepared'):
            with self.subTest(case=case):
                b, p, foe = position()
                if case == 'finish_now':
                    foe.active.damage = 70
                elif case == 'cannot_survive_loss':
                    foe.points = 2
                elif case == 'no_reply':
                    foe.active.energy.clear()
                elif case == 'wrong_promotion':
                    p.bench.append(InPlay(p.active.card, energy=['water', 'water']))
                elif case == 'no_obvious_energy':
                    foe.energy_types = ('water', 'grass')
                else:
                    p.bench[0].energy.append('water')
                self.assertIs(choose(b), choose(b, StrategicAgentV097))

    def test_public_state_only(self):
        b, p, foe = position()
        state = b.rng.getstate()
        choice = choose(b)
        foe.hand.clear()
        foe.deck.reverse()
        self.assertIs(choose(b), choice)
        self.assertEqual(b.rng.getstate(), state)
        self.assertEqual([m.energy for m in p.all_in_play()], [[], []])
        self.assertEqual(foe.active.energy, ['water'])
