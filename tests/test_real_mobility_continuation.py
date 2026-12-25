"""Real full-turn paired mobility regression, separate from stub-only harness tests."""
import unittest

from battle_engine import RuleAgent
from full_policy_paired_rollout import paired_within_turn_rollout
from legal_mobility_actions import enumerate_direct_mobility, apply_direct_mobility
from tools.stages45_48_counterfactual_batch import checkpoint


class RealMobilityContinuationTests(unittest.TestCase):
    @staticmethod
    def real_checkpoint():
        for seed in range(133000, 133200):
            found = checkpoint(seed, 6, "mobility", "pressure")
            if found is not None:
                return found[0]
        raise AssertionError("No reproducible in-turn mobility checkpoint")

    def test_noop_replay_preserves_outcome_and_resources(self):
        battle = self.real_checkpoint()
        initial_rng = battle.rng.getstate()
        result = paired_within_turn_rollout(
            battle, lambda b: None,
            lambda b: RuleAgent().play_turn(b, already_started=True),
            RuleAgent, max_turns=120,
        )
        self.assertEqual(result["baseline"], result["experimental"])
        self.assertTrue(result["paired_rng_at_fork"])
        self.assertFalse(result["forced_end_of_intervention_turn"])
        self.assertEqual(initial_rng, battle.rng.getstate())
        self.assertTrue(battle._in_turn)
        self.assertIn("remaining_energy", result["baseline"])

    def test_enumerated_actions_are_stable_and_have_stay(self):
        battle = self.real_checkpoint()
        before = battle.rng.getstate()
        first = enumerate_direct_mobility(battle)
        self.assertEqual(first, enumerate_direct_mobility(battle))
        self.assertEqual(first[0].action_id, "stay")
        self.assertTrue(all(a.energy_cost >= 0 for a in first))
        self.assertEqual(before, battle.rng.getstate())
        apply_direct_mobility(battle, first[0])
        self.assertEqual(before, battle.rng.getstate())


if __name__ == "__main__":
    unittest.main()
