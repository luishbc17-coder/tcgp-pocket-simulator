import unittest
from tactical_audit_recorder import TacticalAuditRecorder
from test_tactical_error_audit import TacticalErrorAuditTests


class TacticalAuditRecorderTests(unittest.TestCase):
    def test_summary_and_bounded_examples(self):
        fixture = TacticalErrorAuditTests()
        recorder = TacticalAuditRecorder()
        self.assertIsNone(recorder.summary()['missed_wins_per_1000_observations'])
        for _ in range(25):
            battle = fixture.position()
            weak, finish = battle.players[0].active.card.attacks
            self.assertIsNotNone(recorder.observe(battle, weak))
            self.assertIsNone(recorder.observe(battle, finish))
        summary = recorder.summary()
        self.assertEqual(summary['observed_attack_decisions'], 50)
        self.assertEqual(summary['proven_missed_immediate_wins'], 25)
        self.assertEqual(summary['missed_wins_per_1000_observations'], 500)
        self.assertEqual(summary['by_chosen_attack'], {'Weak': 25})
        self.assertEqual(len(summary['examples']), 20)


if __name__ == '__main__':
    unittest.main()
