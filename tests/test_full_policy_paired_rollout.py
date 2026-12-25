import unittest
import sys
from pathlib import Path
from full_policy_paired_rollout import paired_full_policy_rollout, paired_within_turn_rollout


class FullPolicyHarnessTests(unittest.TestCase):
    def test_rejects_missing_checkpoint(self):
        class NotInTurn:
            finished = False
            _in_turn = False
        with self.assertRaises(ValueError):
            paired_full_policy_rollout(NotInTurn(), lambda b: None, lambda: None)

    def test_within_turn_rejects_non_callable_resume(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
        from tools.stages45_48_counterfactual_batch import checkpoint
        battle = next((x[0] for seed in range(133000, 133200)
                       if (x := checkpoint(seed, 6, "mobility", "pressure")) is not None), None)
        self.assertIsNotNone(battle)
        with self.assertRaises(TypeError):
            paired_within_turn_rollout(battle, lambda b: None, None, lambda: None)

    def test_within_turn_rejects_unfinished_resume(self):
        from tools.stages45_48_counterfactual_batch import checkpoint
        from battle_engine import RuleAgent
        battle = next((x[0] for seed in range(133000, 133200)
                       if (x := checkpoint(seed, 6, "mobility", "pressure")) is not None), None)
        self.assertIsNotNone(battle)
        with self.assertRaisesRegex(RuntimeError, "must finish"):
            paired_within_turn_rollout(battle, lambda b: None, lambda b: None, RuleAgent)

    def test_within_turn_uses_callback_on_both_forks(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
        from tools.stages45_48_counterfactual_batch import checkpoint
        from battle_engine import RuleAgent
        battle = next((x[0] for seed in range(133000, 133200)
                       if (x := checkpoint(seed, 6, "mobility", "pressure")) is not None), None)
        self.assertIsNotNone(battle)
        calls = []
        def resume(b):
            calls.append(b.players[b.current].active.card.id)
            b.end_turn()  # Test stub only; NOT a full within-turn policy.
        result = paired_within_turn_rollout(
            battle, lambda b: b.retreat(b.players[b.current].bench[0]),
            resume, RuleAgent)
        self.assertEqual(len(calls), 2)
        self.assertNotEqual(calls[0], calls[1])
        self.assertTrue(result["paired_rng_at_fork"])
        for arm in ("baseline", "experimental"):
            self.assertEqual(len(result[arm]["remaining_energy"]), 2)
            self.assertTrue(all(value >= 0 for value in result[arm]["remaining_energy"]))
        self.assertFalse(result["forced_end_of_intervention_turn"])
        self.assertTrue(battle._in_turn)

    def test_within_turn_requires_real_resume_callback(self):
        class NotInTurn:
            finished = False
            _in_turn = False
        with self.assertRaises(ValueError):
            paired_within_turn_rollout(NotInTurn(), lambda b: None, None, lambda: None)


if __name__ == "__main__":
    unittest.main()
