import unittest
from full_policy_paired_rollout import paired_full_policy_rollout, paired_within_turn_rollout


class FullPolicyHarnessTests(unittest.TestCase):
    def test_rejects_missing_checkpoint(self):
        class NotInTurn:
            finished = False
            _in_turn = False
        with self.assertRaises(ValueError):
            paired_full_policy_rollout(NotInTurn(), lambda b: None, lambda: None)

    def test_within_turn_requires_real_resume_callback(self):
        class NotInTurn:
            finished = False
            _in_turn = False
        with self.assertRaises(ValueError):
            paired_within_turn_rollout(NotInTurn(), lambda b: None, None, lambda: None)


if __name__ == "__main__":
    unittest.main()
