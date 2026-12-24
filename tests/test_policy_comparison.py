import unittest
from unittest.mock import patch

from policy_comparison import run_comparison, _wilson_interval


class PolicyComparisonTests(unittest.TestCase):
    def test_rejects_invalid_counts(self):
        with self.assertRaises(ValueError):
            run_comparison(0)
        with self.assertRaises(ValueError):
            run_comparison(100001)

    def test_confidence_interval_handles_edges(self):
        self.assertIsNone(_wilson_interval(0, 0))
        low, high = _wilson_interval(50, 100)
        self.assertLess(low, 0.5)
        self.assertGreater(high, 0.5)
        self.assertGreaterEqual(_wilson_interval(0, 100)[0], 0)
        self.assertLessEqual(_wilson_interval(100, 100)[1], 1)

    @patch('policy_comparison.run_technical_batch')
    def test_rejects_inconsistent_outcome_accounting(self, batch):
        batch.return_value = {
            'completed': 4, 'failed': 0,
            'outcomes': {'left': 3, 'right': 2, 'draw': 0},
            'tactical_audit': {'observed_attack_decisions': 0,
                              'proven_missed_immediate_wins': 0},
        }
        with self.assertRaisesRegex(RuntimeError, 'Invalid outcome accounting'):
            run_comparison(4, policies=('decision_before_bench_access', 'decision_v0921'))

    @patch('policy_comparison.run_technical_batch')
    def test_rejects_negative_outcomes(self, batch):
        batch.return_value = {
            'completed': 4, 'failed': 0,
            'outcomes': {'left': 5, 'right': -1, 'draw': 0},
            'tactical_audit': {'observed_attack_decisions': 0,
                              'proven_missed_immediate_wins': 0},
        }
        with self.assertRaisesRegex(RuntimeError, 'Invalid outcome accounting'):
            run_comparison(4, policies=('decision_before_bench_access', 'decision_v0921'))

    @patch('policy_comparison.run_technical_batch')
    def test_crossover_assignments_and_winner_mapping(self, batch):
        def fake(*args, **kwargs):
            self.assertEqual(kwargs['round_offset'], 0)
            self.assertEqual(kwargs['games'], 4)
            self.assertTrue(kwargs['tactical_audit'])
            return {
                'completed': 4, 'failed': 0,
                'outcomes': {'left': 3, 'right': 1, 'draw': 0},
                'tactical_audit': {'observed_attack_decisions': 10,
                                   'proven_missed_immediate_wins': 0}}
        batch.side_effect = fake
        report = run_comparison(4)
        self.assertEqual(report['total_games'], 48)
        self.assertEqual(len(report['pairs']), 6)
        for pair in report['pairs']:
            a, b = pair['policies']
            self.assertEqual(pair['wins'], {a: 4, b: 4})
            self.assertFalse(pair['candidate_evaluation']['passes_screen'])
            self.assertEqual(pair['candidate_evaluation']['gain_percentage_points'], 0.0)
            self.assertTrue(pair['candidate_evaluation']['requires_independent_confirmation'])
            self.assertEqual(pair['decisive_win_rate'][a], 0.5)
            self.assertEqual(pair['decisive_win_rate'][b], 0.5)
            self.assertFalse(pair['wins_both_deck_assignments'][a])
            self.assertFalse(pair['wins_both_deck_assignments'][b])
            self.assertLess(pair['win_rate_95pct_interval'][a][0], 0.5)
            self.assertGreater(pair['win_rate_95pct_interval'][a][1], 0.5)
            self.assertEqual(pair['assignments'][0]['decisive_win_rate'][a], 0.75)
            self.assertEqual(pair['assignments'][1]['decisive_win_rate'][a], 0.25)
            self.assertEqual(pair['assignments'][0]['left_policy'], a)
            self.assertEqual(pair['assignments'][1]['left_policy'], b)
        self.assertEqual(batch.call_count, 12)


if __name__ == '__main__':
    unittest.main()
