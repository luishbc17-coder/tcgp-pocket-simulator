import unittest
from battle_engine import RuleAgent
from tools.stages45_48_counterfactual_batch import checkpoint
from experimental_mobility_policy import (
    mobility_candidates, choose_experimental_mobility, apply_experimental_mobility)
from legal_mobility_actions import enumerate_direct_mobility


class ExperimentalMobilityPolicyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.seed = next(seed for seed in range(133000, 133240)
                        if checkpoint(seed, 6, "mobility", "pressure") is not None)

    def battle(self):
        return checkpoint(self.seed, 6, "mobility", "pressure")[0]

    def test_candidates_match_engine_legal_actions(self):
        b = self.battle()
        self.assertEqual(
            {c.action_id for c in mobility_candidates(b)},
            {a.action_id for a in enumerate_direct_mobility(b)})

    def test_scoring_does_not_change_battle_or_rng(self):
        b = self.battle()
        rng = b.rng.getstate()
        log = list(b.log)
        actions = [c.action_id for c in mobility_candidates(b)]
        self.assertEqual(actions, [c.action_id for c in mobility_candidates(b)])
        self.assertEqual(rng, b.rng.getstate())
        self.assertEqual(log, b.log)

    def test_selected_action_is_legal_and_replayable(self):
        b = self.battle()
        chosen = choose_experimental_mobility(b).action_id
        self.assertIn(chosen, {a.action_id for a in enumerate_direct_mobility(b)})
        self.assertEqual(apply_experimental_mobility(b), chosen)
        self.assertTrue(b._in_turn)


if __name__ == "__main__":
    unittest.main()
