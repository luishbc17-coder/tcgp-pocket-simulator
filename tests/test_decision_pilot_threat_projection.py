"""Regression tests for zero-energy threat projection reuse."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from decision_pilot import DecisionPilot


class ThreatProjectionTests(unittest.TestCase):
    def _fixture(self, status=''):
        monster = SimpleNamespace(status=status, energy=[], ability='', can_retreat=True)
        foe = SimpleNamespace(active=monster, bench=[], energy_types=(),
                              all_in_play=lambda: [monster])
        return monster, foe

    def test_no_energy_projection_reuses_original(self):
        monster, foe = self._fixture()
        agent = DecisionPilot()
        with patch.object(agent, '_forecast', return_value={'damage': 42}) as forecast:
            damage = agent._threat(object(), object(), foe)
        self.assertEqual(damage, 42)
        self.assertIs(forecast.call_args.args[1], monster)

    def test_sleeping_projection_does_not_mutate_original(self):
        # Existing behavior: status recovery is evaluated on a separate clone.
        # Use a real dataclass-compatible game object in integration tests;
        # this lightweight test covers the non-mutating branch via mock replace.
        monster, foe = self._fixture('asleep')
        projected = SimpleNamespace(status='asleep', energy=[], ability='')
        agent = DecisionPilot()
        with patch('decision_pilot.replace', return_value=projected), \
             patch.object(agent, '_forecast', return_value={'damage': 10}) as forecast:
            self.assertEqual(agent._threat(object(), object(), foe), 10)
        self.assertEqual(monster.status, 'asleep')
        self.assertEqual(projected.status, '')
        self.assertIs(forecast.call_args.args[1], projected)


if __name__ == '__main__':
    unittest.main()
