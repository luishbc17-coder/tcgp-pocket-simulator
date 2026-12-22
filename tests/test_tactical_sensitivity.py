"""Sensitivity controls for deterministic missed-win detector.

These tests use intentionally constructed states, not metagame decks.
A passing test proves the detector can flag these examples, not that
zero observed misses in natural matches means zero tactical mistakes.
"""
import unittest
from dataclasses import replace

from battle_engine import Attack, Card, InPlay
from tactical_error_audit import missed_immediate_win
from test_tactical_error_audit import TacticalErrorAuditTests


class TacticalSensitivityTests(unittest.TestCase):
    def position(self):
        return TacticalErrorAuditTests().position()

    def test_detects_missed_win_at_one_point_from_victory(self):
        battle = self.position()
        battle.players[0].points = 2
        weak = battle.players[0].active.card.attacks[0]
        record = missed_immediate_win(battle, weak)
        self.assertIsNotNone(record)
        self.assertEqual(record['winning_attack'], 'Finish')

    def test_detects_missed_win_with_two_point_target(self):
        battle = self.position()
        battle.players[0].points = 1
        foe = battle.players[1].active
        foe.card = replace(foe.card, points=2)
        weak = battle.players[0].active.card.attacks[0]
        record = missed_immediate_win(battle, weak)
        self.assertIsNotNone(record)
        self.assertEqual(record['winning_attack'], 'Finish')

    def test_no_false_positive_when_alternative_cannot_ko(self):
        battle = self.position()
        battle.players[1].active.card = replace(
            battle.players[1].active.card, hp=100)
        weak = battle.players[0].active.card.attacks[0]
        self.assertIsNone(missed_immediate_win(battle, weak))

    def test_no_false_positive_when_selected_attack_wins(self):
        battle = self.position()
        strong = battle.players[0].active.card.attacks[1]
        self.assertIsNone(missed_immediate_win(battle, strong))

    def test_no_false_positive_when_winning_attack_unaffordable(self):
        battle = self.position()
        active = battle.players[0].active
        active.card = replace(active.card, attacks=(
            Attack('Weak', ('water',), 10),
            Attack('Finish', ('water', 'water'), 60),
        ))
        self.assertIsNone(missed_immediate_win(
            battle, active.card.attacks[0]))


if __name__ == '__main__':
    unittest.main()
