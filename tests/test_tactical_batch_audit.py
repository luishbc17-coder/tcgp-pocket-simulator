import unittest

from batch_runner import run_technical_batch
from test_ablation_v09211 import varied
from test_match_diagnostics import deck


class TacticalBatchAuditTests(unittest.TestCase):
    def test_opt_in_preserves_outcomes(self):
        left, right = varied(), deck('rival')
        options = dict(
            games=4, seed=771900, agent_mode='baseline',
            keep_replay=False, collect_details=False, collect_outcomes=True,
        )
        standard = run_technical_batch(left, right, **options)
        audited = run_technical_batch(left, right, tactical_audit=True, **options)
        self.assertEqual(standard['completed'], 4)
        self.assertEqual(audited['completed'], 4)
        self.assertEqual(standard['round_outcomes'], audited['round_outcomes'])
        self.assertEqual(standard['outcomes'], audited['outcomes'])
        self.assertIsNone(standard['tactical_audit'])
        summary = audited['tactical_audit']
        self.assertEqual(summary['schema'], 1)
        self.assertGreaterEqual(summary['observed_attack_decisions'], 0)
        self.assertGreaterEqual(summary['proven_missed_immediate_wins'], 0)
        self.assertLessEqual(
            summary['proven_missed_immediate_wins'],
            summary['observed_attack_decisions'],
        )

    def test_invalid_flag_rejected(self):
        with self.assertRaises(ValueError):
            run_technical_batch([], [], tactical_audit='yes')


if __name__ == '__main__':
    unittest.main()
