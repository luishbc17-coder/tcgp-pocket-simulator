import unittest
import importlib
from experimental_mobility.settings import CONFIG


class Compatibility(unittest.TestCase):
    def test_imports(self):
        old = importlib.import_module("legal_mobility_actions")
        new = importlib.import_module("experimental_mobility.actions")
        for symbol in old.__all__:
            self.assertIs(getattr(old, symbol), getattr(new, symbol))
        old = importlib.import_module("experimental_mobility_learning")
        new = importlib.import_module("experimental_mobility.learning")
        for symbol in old.__all__:
            self.assertIs(getattr(old, symbol), getattr(new, symbol))
        old = importlib.import_module("tactical_mobility_experiment")
        new = importlib.import_module("experimental_mobility.scoring")
        for symbol in old.__all__:
            self.assertIs(getattr(old, symbol), getattr(new, symbol))
        old = importlib.import_module("full_policy_paired_rollout")
        new = importlib.import_module("experimental_mobility.rollouts")
        for symbol in old.__all__:
            self.assertIs(getattr(old, symbol), getattr(new, symbol))

    def test_frozen_cost(self):
        from tactical_mobility_experiment import MobilityCandidate, score_candidate
        c = MobilityCandidate("move", True, 1, 0, 1)
        self.assertAlmostEqual(score_candidate(c) - CONFIG.extra_energy, -.30)
