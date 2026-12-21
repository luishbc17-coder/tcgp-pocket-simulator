import json
import unittest
from itertools import count
from unittest.mock import patch
from battle_engine import Card, Attack
from strategic_agent import StrategicAgentV097
from champion_decisions import audit_match, summarize


def deck(prefix):
    return [Card(f'{prefix}{i}', f'{prefix}{i}', 'pokemon', hp=100, points=1,
                 element='water', attacks=(Attack('One', ('water',), 40),
                  Attack('Two', ('water',), 30))) for i in range(10) for _ in range(2)]


class DecisionAuditTests(unittest.TestCase):
    def test_exact_replays_and_generalized_features(self):
        rows = [audit_match(deck('L'), deck('R'), ('water',), ('water',), {},
                            745123, offset, factory=StrategicAgentV097,
                            policy_id='test-strategic') for offset in range(4)]
        self.assertEqual(rows[0], audit_match(deck('L'), deck('R'), ('water',),
                         ('water',), {}, 745123, 0, factory=StrategicAgentV097,
                         policy_id='test-strategic'))
        for row in rows:
            self.assertEqual(row['executions'], 2+len(row['branches']))
            self.assertEqual(len({b['kind'] for b in row['branches']}), len(row['branches']))
            for b in row['branches']:
                self.assertTrue(b['verified'])
                self.assertEqual(b['delta'], int(b['outcome']=='left')-int(row['reference']=='left'))
                self.assertGreaterEqual(b['options'], 2)
                self.assertNotIn('L0', json.dumps(b))
                self.assertNotIn('R0', json.dumps(b))
        summary = summarize(rows)
        self.assertGreater(summary['energy']['verified'], 0)
        self.assertGreater(summary['attack']['verified'], 0)
        for v in summary.values():
            self.assertEqual(v['verified'], v['improved']+v['worsened']+v['unchanged'])

    def test_replay_mismatch_is_rejected(self):
        # Every state capture has a different token, so a replay must fail.
        with patch('champion_decisions._state', side_effect=lambda _b, c=count(): next(c)):
            with self.assertRaisesRegex(ValueError, 'Unverified match'):
                audit_match(deck('L'), deck('R'), ('water',), ('water',), {},
                            745123, 0, factory=StrategicAgentV097,
                            policy_id='test-strategic')

    def test_invalid_reference_identity(self):
        with self.assertRaises(ValueError):
            audit_match([], [], (), (), {}, 1, 0, factory=StrategicAgentV097)
