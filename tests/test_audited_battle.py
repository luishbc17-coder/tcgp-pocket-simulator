import unittest
from copy import deepcopy
from audited_battle import AuditedBattle
from battle_engine import Attack, Card, InPlay, RuleError
from test_ablation_v09211 import varied
from test_match_diagnostics import deck


class AuditedBattleTests(unittest.TestCase):
    def position(self, cls=AuditedBattle):
        battle = cls(varied(), deck('rival'), seed=15, force_first=0)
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

    def test_real_attack_records_missed_win(self):
        battle = self.position()
        battle.attack(battle.players[0].active.card.attacks[0])
        summary = battle.tactical_recorder.summary()
        self.assertEqual(summary['observed_attack_decisions'], 1)
        self.assertEqual(summary['proven_missed_immediate_wins'], 1)

    def test_invalid_attack_does_not_count(self):
        battle = self.position()
        with self.assertRaises(RuleError):
            battle.attack(Attack('Illegal', ('water',), 999))
        self.assertEqual(battle.tactical_recorder.observed, 0)

    def test_correct_win_is_not_error(self):
        battle = self.position()
        battle.attack(battle.players[0].active.card.attacks[1])
        self.assertTrue(battle.finished)
        self.assertEqual(battle.tactical_recorder.observed, 1)
        self.assertEqual(battle.tactical_recorder.missed_wins, 0)

    def test_audit_preserves_gameplay(self):
        base = self.position(cls=__import__('battle_engine').Battle)
        audited = self.position()
        base.attack(base.players[0].active.card.attacks[0])
        audited.attack(audited.players[0].active.card.attacks[0])
        self.assertEqual(base.players, audited.players)
        self.assertEqual(base.log, audited.log)
        self.assertEqual(base.rng.getstate(), audited.rng.getstate())


if __name__ == '__main__':
    unittest.main()
