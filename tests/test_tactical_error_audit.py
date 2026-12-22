import unittest
from copy import deepcopy
from dataclasses import replace

from battle_engine import Attack, Battle, Card, InPlay
from tactical_error_audit import missed_immediate_win
from test_ablation_v09211 import varied
from test_match_diagnostics import deck


class TacticalErrorAuditTests(unittest.TestCase):
    def position(self):
        battle = Battle(varied(), deck('rival'), seed=15, force_first=0)
        battle.current = 0
        battle.turn = 4
        battle._in_turn = True
        own, foe = battle.players
        own.active = InPlay(Card(
            'attacker', 'Attacker', 'pokemon', hp=100, element='water',
            attacks=(Attack('Weak', ('water',), 10),
                     Attack('Finish', ('water',), 60)),
        ), energy=['water'])
        own.bench = []
        own.points = 2
        foe.active = InPlay(Card('foe', 'Foe', 'pokemon', hp=50,
                                 points=1, element='water'))
        foe.bench = []
        return battle

    def test_detects_missed_win_without_mutating_battle(self):
        battle = self.position()
        before = deepcopy(battle.players)
        rng = battle.rng.getstate()
        weak = battle.players[0].active.card.attacks[0]
        record = missed_immediate_win(battle, weak)
        self.assertEqual(record['kind'], 'missed_immediate_win')
        self.assertEqual(record['chosen_attack'], 'Weak')
        self.assertEqual(record['winning_attack'], 'Finish')
        self.assertEqual(record['confidence'], 'deterministic_public_state')
        self.assertEqual(battle.players, before)
        self.assertEqual(battle.rng.getstate(), rng)

    def test_correct_win_is_not_error(self):
        battle = self.position()
        finish = battle.players[0].active.card.attacks[1]
        self.assertIsNone(missed_immediate_win(battle, finish))

    def test_unproven_random_attack_is_not_error(self):
        battle = self.position()
        active = battle.players[0].active
        active.card = replace(active.card, attacks=(
            Attack('Coin', ('water',), 10, 'coin_bonus_30'),
            Attack('Finish', ('water',), 60),
        ))
        self.assertIsNone(missed_immediate_win(battle, active.card.attacks[0]))

    def test_illegal_attack_is_not_error(self):
        battle = self.position()
        self.assertIsNone(missed_immediate_win(
            battle, Attack('Not available', ('water',), 10)))


if __name__ == '__main__':
    unittest.main()
