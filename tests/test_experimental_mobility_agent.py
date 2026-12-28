import unittest
from battle_engine import RuleAgent
from experimental_mobility_agent import ExperimentalMobilityAgent


class ExperimentalMobilityAgentTests(unittest.TestCase):
    def test_opt_in_subclass_keeps_baseline_untouched(self):
        self.assertTrue(issubclass(ExperimentalMobilityAgent, RuleAgent))
        self.assertIsNot(ExperimentalMobilityAgent, RuleAgent)

    def test_per_game_counters_start_empty(self):
        agent = ExperimentalMobilityAgent()
        self.assertEqual(agent.mobility_decisions, 0)
        self.assertEqual(agent.mobility_retreats, 0)
        self.assertEqual(dict(agent.pilot_counts), {})
        self.assertEqual(agent.decision_records, [])


if __name__ == "__main__":
    unittest.main()
