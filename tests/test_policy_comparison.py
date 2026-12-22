import unittest
from unittest.mock import patch

from policy_comparison import run_comparison


class PolicyComparisonTests(unittest.TestCase):
    def test_rejects_invalid_counts(self):
        with self.assertRaises(ValueError):
            run_comparison(0)
        with self.assertRaises(ValueError):
            run_comparison(100001)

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
            self.assertEqual(pair['decisive_win_rate'][a], 0.5)
            self.assertEqual(pair['decisive_win_rate'][b], 0.5)
            self.assertEqual(pair['assignments'][0]['left_policy'], a)
            self.assertEqual(pair['assignments'][1]['left_policy'], b)
        self.assertEqual(batch.call_count, 12)


if __name__ == '__main__':
    unittest.main()
